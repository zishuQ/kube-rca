"""Import the verified official corpus into PostgreSQL and native LightRAG.

The command deliberately has no local vector or application-side graph mode. Each
manifest document is recorded in PostgreSQL before its normalized sections are
submitted to LightRAG, preserving a stable file-source bridge for citations.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cloud_diag.bootstrap import load_env  # noqa: E402
from cloud_diag.clients.lightrag import LightRAGClient  # noqa: E402
from cloud_diag.config import AppSettings, LightRAGSettings  # noqa: E402
from cloud_diag.db.connection import Database  # noqa: E402
from cloud_diag.db.migrations import upgrade as upgrade_database  # noqa: E402
from cloud_diag.ingest.alignment import AlignmentService  # noqa: E402
from cloud_diag.ingest.chunk_policy import ChunkPolicy  # noqa: E402
from cloud_diag.ingest.normalizers import (  # noqa: E402
    DocumentInput,
    NormalizationContext,
    NormalizerRegistry,
    default_registry,
)
from cloud_diag.ingest.normalizers.base import DocumentKind  # noqa: E402
from cloud_diag.ingest.service import IngestionService  # noqa: E402
from cloud_diag.provenance.hashing import sha256_text  # noqa: E402
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor  # noqa: E402
from cloud_diag.provenance.source_registry import SourceRegistry  # noqa: E402
from cloud_diag.retrieval.terminology import MixedTokenizer  # noqa: E402

LICENSE_IDS = {"kubernetes": "CC-BY-4.0"}
PRODUCTS = frozenset(LICENSE_IDS)
NORMALIZATION_VERSION = "v3-native-kg"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-dir", type=Path, default=ROOT / "corpus")
    parser.add_argument(
        "--database-url",
        default=os.getenv("CLOUD_DIAG_DATABASE_URL", AppSettings().database_url),
        help="PostgreSQL SQLAlchemy URL; defaults to CLOUD_DIAG_DATABASE_URL.",
    )
    parser.add_argument(
        "--lightrag-url", default=os.getenv("LIGHTRAG_BASE_URL", "http://localhost:9621")
    )
    parser.add_argument("--api-key", default=os.getenv("LIGHTRAG_API_KEY", ""))
    parser.add_argument("--product", choices=sorted(PRODUCTS), default="kubernetes")
    parser.add_argument("--troubleshooting-only", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--progress-every", type=int, default=25)
    parser.add_argument("--wait", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--wait-timeout", type=float, default=7200.0)
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit must be non-negative")
    if args.progress_every < 1:
        parser.error("--progress-every must be positive")
    if args.wait_timeout <= 0 or args.poll_seconds <= 0:
        parser.error("--wait-timeout and --poll-seconds must be positive")
    return args


def load_manifest(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Manifest not found: {path}")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid manifest JSON at line {line_number}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Manifest record {line_number} is not an object")
        document_id = str(value.get("document_id") or "")
        if not document_id or document_id in seen:
            raise ValueError(f"Missing or duplicate document_id at line {line_number}")
        if value.get("product") not in PRODUCTS:
            continue
        seen.add(document_id)
        records.append(value)
    return records


def select_records(
    records: Iterable[dict[str, Any]], args: argparse.Namespace
) -> list[dict[str, Any]]:
    selected = [record for record in records if record.get("product") == args.product]
    if args.troubleshooting_only:
        selected = [record for record in selected if bool(record.get("is_troubleshooting"))]
    return selected[: args.limit] if args.limit else selected


def _safe_path(corpus_dir: Path, relative: str) -> Path:
    root = corpus_dir.resolve()
    candidate = (root / relative).resolve()
    if not relative or Path(relative).is_absolute() or not candidate.is_relative_to(root):
        raise ValueError(f"Invalid corpus-relative path: {relative!r}")
    return candidate


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verified_content(corpus_dir: Path, record: dict[str, Any]) -> str:
    original = _safe_path(corpus_dir, str(record["original_path"]))
    normalized = _safe_path(corpus_dir, str(record["normalized_path"]))
    if not original.is_file() or not normalized.is_file():
        raise FileNotFoundError(f"Missing corpus material for {record['document_id']}")
    if _sha256_file(original) != str(record["sha256_original"]):
        raise ValueError(f"Original SHA-256 mismatch for {record['document_id']}")
    if _sha256_file(normalized) != str(record["sha256_normalized"]):
        raise ValueError(f"Normalized SHA-256 mismatch for {record['document_id']}")
    content = normalized.read_text(encoding="utf-8")
    if not content.strip() or sha256_text(content) != str(record["sha256_normalized"]):
        raise ValueError(f"Normalized content mismatch for {record['document_id']}")
    return content


def _language(value: object) -> str:
    return "zh-CN" if str(value).casefold() == "zh-cn" else "en"


def _kind(source_path: str) -> DocumentKind:
    suffix = Path(source_path).suffix.casefold()
    if suffix in {".md", ".mdx"}:
        return "markdown"
    if suffix in {".yaml", ".yml"}:
        return "kubernetes_yaml"
    return "text"


def _version(record: dict[str, Any]) -> str:
    return str(record.get("version") or "current").strip() or "current"


def _license_url(repository_url: str, commit_sha: str, license_path: str) -> str:
    repository = repository_url.removesuffix(".git").rstrip("/")
    return f"{repository}/blob/{commit_sha}/{license_path.lstrip('/')}"


def _neutral_path(source_path: str) -> str:
    path = source_path.replace("\\", "/").lstrip("/")
    for language in ("en", "zh-cn"):
        prefix = f"content/{language}/"
        if path.startswith(prefix):
            return f"content/<language>/{path[len(prefix) :]}"
    return path


def _source_descriptor(
    record: dict[str, Any], alignment: dict[str, Any] | None = None
) -> SourceDescriptor:
    product = str(record["product"])
    commit_sha = str(record["commit_sha"])
    metadata: dict[str, Any] = {
        "normalization_version": NORMALIZATION_VERSION,
        "document_id": record["document_id"],
        "source_path": record["source_path"],
        "source_url": record.get("source_url", ""),
        "original_path": record["original_path"],
        "normalized_path": record["normalized_path"],
        "paired_document_id": record.get("paired_document_id", ""),
        "tags": record.get("tags", []),
        "is_troubleshooting": bool(record.get("is_troubleshooting")),
        "alignment_key": _neutral_path(str(record["source_path"])),
    }
    if alignment:
        metadata.update(alignment)
    return SourceDescriptor(
        canonical_url=str(record["canonical_url"]),
        repository_url=str(record["source_repository"]),
        product=product,  # type: ignore[arg-type]
        source_tier="official",
        language=_language(record.get("language")),  # type: ignore[arg-type]
        product_version=_version(record),
        commit_sha=commit_sha,
        license_id=LICENSE_IDS[product],
        license_url=_license_url(
            str(record["source_repository"]), commit_sha, str(record.get("license") or "LICENSE")
        ),
        content_sha256=str(record["sha256_normalized"]),
        fetched_at=datetime.now(UTC),
        metadata=metadata,
    )


def _sections_for_record(
    corpus_dir: Path, record: dict[str, Any], normalizers: NormalizerRegistry
) -> list[NormalizedSection]:
    content = _verified_content(corpus_dir, record)
    document = DocumentInput(
        path=str(record["source_path"]), kind=_kind(str(record["source_path"])), content=content
    )
    source = _source_descriptor(record)
    context = NormalizationContext(
        product=source.product,
        language=source.language,
        product_version=source.product_version,
        document_path=document.path,
    )
    return normalizers.for_kind(document.kind).normalize(document, context)


def _pair_alignment(
    corpus_dir: Path, records: list[dict[str, Any]], normalizers: NormalizerRegistry
) -> dict[str, dict[str, Any]]:
    by_id = {str(record["document_id"]): record for record in records}
    result: dict[str, dict[str, Any]] = {}
    visited: set[str] = set()
    for document_id, record in by_id.items():
        paired_id = str(record.get("paired_document_id") or "")
        if not paired_id or paired_id not in by_id or document_id in visited:
            continue
        paired = by_id[paired_id]
        visited.update({document_id, paired_id})
        left = _sections_for_record(corpus_dir, record, normalizers)
        right = _sections_for_record(corpus_dir, paired, normalizers)
        left_map: dict[str, str] = {}
        right_map: dict[str, str] = {}
        confidence = 1.0
        if len(left) == len(right):
            for index, (left_section, right_section) in enumerate(zip(left, right, strict=True)):
                key = f"position:{index}"
                left_map[left_section.anchor] = key
                right_map[right_section.anchor] = key
            confidence = 0.78
            strategy = "paired_position"
        else:
            right_anchors = {section.anchor for section in right}
            for section in left:
                if section.anchor in right_anchors:
                    left_map[section.anchor] = f"anchor:{section.anchor}"
                    right_map[section.anchor] = f"anchor:{section.anchor}"
            strategy = "paired_exact_anchor"
        result[document_id] = {
            "alignment_pair_document_id": paired_id,
            "alignment_strategy": strategy,
            "section_alignment": left_map,
            "section_alignment_confidence": {key: confidence for key in left_map},
        }
        result[paired_id] = {
            "alignment_pair_document_id": document_id,
            "alignment_strategy": strategy,
            "section_alignment": right_map,
            "section_alignment_confidence": {key: confidence for key in right_map},
        }
    return result


async def _wait_for_tracks(
    client: LightRAGClient, track_ids: set[str], timeout: float, poll_seconds: float
) -> None:
    if not track_ids:
        return
    deadline = asyncio.get_running_loop().time() + timeout
    pending = set(track_ids)
    while pending:
        if asyncio.get_running_loop().time() >= deadline:
            raise TimeoutError(f"LightRAG indexing did not finish for {len(pending)} tracks")
        for track_id in tuple(pending):
            payload = await client.track_status(track_id)
            summary = payload.get("status_summary", {})
            if not isinstance(summary, dict):
                continue
            normalized = {
                str(key).lower().rsplit(".", 1)[-1]: int(value) for key, value in summary.items()
            }
            total = int(payload.get("total_count") or sum(normalized.values()))
            failed = normalized.get("failed", 0)
            processed = normalized.get("processed", 0)
            if failed:
                raise RuntimeError(f"LightRAG track {track_id} has {failed} failed documents")
            if total and processed >= total:
                pending.remove(track_id)
        if pending:
            await asyncio.sleep(poll_seconds)


async def run(args: argparse.Namespace) -> dict[str, int]:
    corpus_dir = args.corpus_dir.resolve()
    records = select_records(load_manifest(corpus_dir / "manifest.jsonl"), args)
    await upgrade_database(args.database_url)
    database = Database(args.database_url)
    client = LightRAGClient(
        LightRAGSettings(
            base_url=args.lightrag_url,
            api_key=args.api_key or None,
            require_cloud_native_extension=True,
        )
    )
    normalizers = default_registry()
    registry = SourceRegistry(database, MixedTokenizer().normalize_for_search)
    indexed_tracks: dict[str, str] = {}
    if args.wait:
        status_counts = await client.document_status_counts()
        if status_counts.get("failed", 0):
            await client.reprocess_failed()
        section_rows = await database.fetch_all("SELECT DISTINCT file_source FROM sections")
        file_sources = [str(row["file_source"]) for row in section_rows]
        indexed_tracks = await client.find_document_tracks(file_sources)
    service = IngestionService(
        database,
        registry,
        normalizers,
        AlignmentService(),
        ChunkPolicy(),
        client,
        retry_failed_tracks=True,
        indexed_tracks=indexed_tracks,
    )
    alignments = _pair_alignment(corpus_dir, records, normalizers)
    tracks: set[str] = set()
    job_ids: set[str] = set()
    imported = 0
    sections = 0
    try:
        await client.verify_compatibility()
        for index, record in enumerate(records, start=1):
            content = _verified_content(corpus_dir, record)
            source = _source_descriptor(record, alignments.get(str(record["document_id"])))
            result = await service.ingest(
                source,
                [
                    DocumentInput(
                        path=str(record["source_path"]),
                        kind=_kind(str(record["source_path"])),
                        content=content,
                    )
                ],
            )
            imported += 1
            sections += len(result.section_ids)
            tracks.update(result.track_ids)
            job_ids.update(result.job_ids)
            if index == 1 or index == len(records) or index % args.progress_every == 0:
                print(
                    (
                        f"[import {index}/{len(records)}] documents={imported} "
                        f"sections={sections} tracks={len(tracks)}"
                    ),
                    flush=True,
                )
        job_rows = (
            await database.fetch_all(
                "SELECT id, remote_state, status, lightrag_track_id FROM ingestion_jobs "
                "WHERE id IN :job_ids",
                {"job_ids": sorted(job_ids)},
                expanding=("job_ids",),
            )
            if job_ids
            else []
        )
        unfinished = [
            row
            for row in job_rows
            if str(row["remote_state"] or row["status"])
            not in {"confirmed", "completed", "submitted", "unknown_reconciled"}
            or not row["lightrag_track_id"]
        ]
        missing_jobs = len(job_ids - {str(row["id"]) for row in job_rows})
        unfinished_count = len(unfinished) + missing_jobs
        if args.wait and tracks and not unfinished_count:
            await _wait_for_tracks(client, tracks, args.wait_timeout, args.poll_seconds)
        complete = bool(tracks) and not unfinished_count
        label = "import complete" if complete else "import incomplete"
        print(
            f"[{label}] documents={imported} sections={sections} "
            f"tracks={len(tracks)} unfinished_jobs={unfinished_count}"
        )
        return {
            "documents": imported,
            "sections": sections,
            "tracks": len(tracks),
            "complete": complete,
            "unfinished_jobs": unfinished_count,
        }
    finally:
        await client.close()
        await database.close()


def main() -> None:
    result = asyncio.run(run(parse_args()))
    if not result.get("complete"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
