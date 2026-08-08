"""Import the prepared Kubernetes bilingual corpus into cloud-diag.

The corpus is intentionally imported page-by-page into the provenance registry
and section-by-section into LightRAG. This preserves canonical URLs and
language/version metadata while keeping each LightRAG request below the API
batch limit. The operation is idempotent: completed source versions with an
active ingestion job are not submitted again.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cloud_diag.bootstrap import load_env  # noqa: E402
from cloud_diag.clients.lightrag import (  # noqa: E402
    LightRAGClient,
    LightRAGError,
    LightRAGTrackResponse,
)
from cloud_diag.config import LightRAGSettings  # noqa: E402
from cloud_diag.db.connection import Database  # noqa: E402
from cloud_diag.ingest.alignment import AlignmentService  # noqa: E402
from cloud_diag.ingest.chunk_policy import ChunkPolicy  # noqa: E402
from cloud_diag.ingest.normalizers import (  # noqa: E402
    DocumentInput,
    NormalizationContext,
    default_registry,
)
from cloud_diag.provenance.hashing import sha256_text, stable_id  # noqa: E402
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor  # noqa: E402
from cloud_diag.provenance.source_registry import SourceRegistry  # noqa: E402
from cloud_diag.retrieval.entity_index import EntityIndex  # noqa: E402
from cloud_diag.retrieval.metadata import HybridEntityExtractor  # noqa: E402
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard  # noqa: E402

LICENSE_IDS = {
    "kubernetes": "CC-BY-4.0",
    "helm": "MIT",
    "docker": "Apache-2.0",
}
PRODUCTS = {"kubernetes", "helm", "docker"}
# Alignment metadata is persisted with normalized sections.  Bump this when
# its shape changes so an existing SQLite database cannot silently keep stale
# section ids from a previous import.
NORMALIZATION_VERSION = "v2"
DEFAULT_PRODUCTS = {"kubernetes"}


@dataclass(frozen=True, slots=True)
class PendingText:
    source_version_id: str
    text: str
    file_source: str


@dataclass(frozen=True, slots=True)
class PreparedRecord:
    content: str
    kind: str
    sections: list[NormalizedSection]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-dir", type=Path, default=ROOT / "corpus")
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("CLOUD_DIAG_DATABASE", str(ROOT / "data" / "cloud_diag.sqlite3"))),
    )
    parser.add_argument(
        "--lightrag-url", default=os.getenv("LIGHTRAG_BASE_URL", "http://localhost:9621")
    )
    parser.add_argument("--api-key", default=os.getenv("LIGHTRAG_API_KEY", ""))
    parser.add_argument(
        "--product", choices=sorted(PRODUCTS), action="append", help="Restrict products"
    )
    parser.add_argument(
        "--all-products",
        action="store_true",
        help="Import every product in the manifest (default is Kubernetes only)",
    )
    parser.add_argument(
        "--troubleshooting-only",
        action="store_true",
        help="Import only manifest records marked as troubleshooting material",
    )
    parser.add_argument(
        "--exclude-helm-i18n-non-zh",
        action="store_true",
        help=(
            "Exclude Helm i18n locales other than i18n/zh "
            "(the manifest labels most of them as en)"
        ),
    )
    parser.add_argument(
        "--helm-version",
        choices=("helm-v3", "helm-v4"),
        action="append",
        help="Restrict Helm records to one or more version trees; other products are unchanged",
    )
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument(
        "--lightrag-timeout",
        type=float,
        default=120.0,
        help="HTTP timeout in seconds for each LightRAG request (default: 120)",
    )
    parser.add_argument(
        "--lightrag-retries",
        type=int,
        default=3,
        help="Retries after transient LightRAG failures (default: 3)",
    )
    parser.add_argument(
        "--progress-every",
        type=int,
        default=25,
        help="Print document progress every N records (1 prints every record)",
    )
    parser.add_argument("--limit", type=int, default=0, help="Process at most N manifest records")
    parser.add_argument(
        "--skip-lightrag",
        action="store_true",
        help="Populate SQLite only; do not submit documents to LightRAG",
    )
    parser.add_argument(
        "--force-lightrag",
        action="store_true",
        help="Submit source versions even when an active ingestion job exists",
    )
    parser.add_argument(
        "--refresh-sections",
        action="store_true",
        help="Re-normalize and replace existing SQLite sections; cannot submit to LightRAG",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= 200:
        parser.error("--batch-size must be between 1 and 200")
    if args.limit < 0:
        parser.error("--limit must be non-negative")
    if not 1 <= args.progress_every <= 100_000:
        parser.error("--progress-every must be between 1 and 100000")
    if not 1 <= args.lightrag_timeout <= 120:
        parser.error("--lightrag-timeout must be between 1 and 120 seconds")
    if not 0 <= args.lightrag_retries <= 10:
        parser.error("--lightrag-retries must be between 0 and 10")
    if args.refresh_sections and not args.skip_lightrag:
        parser.error("--refresh-sections requires --skip-lightrag")
    return args


def load_manifest(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Manifest not found: {path}")
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {path}:{line_number}: {exc}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"Manifest record {line_number} is not an object")
        document_id = str(record.get("document_id", ""))
        if not document_id or document_id in seen_ids:
            raise ValueError(f"Missing or duplicate document_id at line {line_number}")
        product = str(record.get("product", ""))
        if product not in PRODUCTS:
            raise ValueError(f"Unsupported product {product!r} at line {line_number}")
        seen_ids.add(document_id)
        records.append(record)
    return records


def select_records(
    records: list[dict[str, Any]], args: argparse.Namespace
) -> list[dict[str, Any]]:
    """Select the active corpus without changing manifest provenance.

    Kubernetes is the default product so a plain import cannot accidentally
    populate the bilingual index with the archived Helm/Docker records.  The
    other products remain available only through an explicit ``--product`` or
    ``--all-products`` choice for compatibility with existing manifests.
    """

    selected = records
    requested_products = getattr(args, "product", None)
    if requested_products:
        products = set(requested_products)
    elif getattr(args, "all_products", False):
        products = PRODUCTS
    elif getattr(args, "exclude_helm_i18n_non_zh", False) or getattr(args, "helm_version", None):
        # These legacy switches are Helm-specific and therefore count as an
        # explicit opt-in even when --product was omitted.
        products = DEFAULT_PRODUCTS | {"helm"}
    else:
        products = DEFAULT_PRODUCTS
    selected = [record for record in selected if record["product"] in products]
    if args.troubleshooting_only:
        selected = [record for record in selected if bool(record["is_troubleshooting"])]
    if args.exclude_helm_i18n_non_zh:
        selected = [
            record
            for record in selected
            if not (
                record["product"] == "helm"
                and str(record["source_path"]).startswith("i18n/")
                and not str(record["source_path"]).startswith("i18n/zh/")
            )
        ]
    if args.helm_version:
        versions = set(args.helm_version)
        selected = [
            record
            for record in selected
            if record["product"] != "helm" or record.get("version") in versions
        ]
    return selected


def _safe_path(corpus_dir: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute():
        raise ValueError(f"Invalid corpus-relative path: {relative!r}")
    root = corpus_dir.resolve()
    path = (corpus_dir / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Corpus path escapes corpus directory: {relative!r}")
    return path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verify_record(corpus_dir: Path, record: dict[str, Any]) -> tuple[Path, str]:
    original = _safe_path(corpus_dir, str(record["original_path"]))
    normalized = _safe_path(corpus_dir, str(record["normalized_path"]))
    if not original.is_file() or not normalized.is_file():
        raise FileNotFoundError(f"Missing raw/normalized file for {record['document_id']}")
    if _sha256_file(original) != str(record["sha256_original"]):
        raise ValueError(f"Original SHA-256 mismatch for {record['document_id']}")
    if _sha256_file(normalized) != str(record["sha256_normalized"]):
        raise ValueError(f"Normalized SHA-256 mismatch for {record['document_id']}")
    content = normalized.read_text(encoding="utf-8")
    if not content.strip() or sha256_text(content) != str(record["sha256_normalized"]):
        raise ValueError(f"Normalized text hash/contents mismatch for {record['document_id']}")
    return normalized, content


def _language(value: str) -> str:
    return "zh-CN" if value.lower() == "zh-cn" else value


def _language_neutral_path(source_path: str) -> str:
    """Return a stable path key shared by the English and Chinese trees."""

    path = source_path.replace("\\", "/").lstrip("/")
    for language in ("en", "zh-cn"):
        prefix = f"content/{language}/"
        if path.startswith(prefix):
            return f"content/<language>/{path[len(prefix):]}"
    return path


def _alignment_page_key(record: dict[str, Any]) -> str:
    explicit = str(record.get("alignment_key") or "").strip()
    if explicit:
        return explicit
    if str(record.get("product")) == "kubernetes" and str(
        record.get("paired_document_id") or ""
    ).strip():
        return _language_neutral_path(str(record["source_path"]))
    return str(record.get("canonical_url") or record.get("source_path") or "")


def _version(record: dict[str, Any]) -> str:
    value = str(record.get("version") or "").strip()
    return value or "current"


def _license_url(repository_url: str, commit_sha: str, license_path: str) -> str:
    base = repository_url.rstrip("/")
    if base.endswith(".git"):
        base = base[:-4]
    return f"{base}/blob/{commit_sha}/{license_path.lstrip('/')}"


def _kind(product: str, source_path: str) -> str:
    path = source_path.replace("\\", "/")
    name = path.rsplit("/", 1)[-1].lower()
    suffix = Path(name).suffix.lower()
    if suffix in {".md", ".mdx"}:
        return "markdown"
    if product == "kubernetes" and suffix in {".yaml", ".yml"}:
        return "kubernetes_yaml"
    if product == "helm" and suffix in {".yaml", ".yml", ".json", ".toml"}:
        return "helm"
    if product == "docker" and name in {"dockerfile", "containerfile"}:
        return "dockerfile"
    return "text"


def _source_descriptor(
    record: dict[str, Any], alignment_metadata: dict[str, Any] | None = None
) -> SourceDescriptor:
    product = str(record["product"])
    commit_sha = str(record["commit_sha"])
    license_path = str(record.get("license") or "LICENSE")
    metadata = {
        "normalization_version": NORMALIZATION_VERSION,
        "document_id": record["document_id"],
        "source_path": record["source_path"],
        "source_url": record.get("source_url", ""),
        "original_path": record["original_path"],
        "normalized_path": record["normalized_path"],
        "sha256_original": record["sha256_original"],
        "sha256_normalized": record["sha256_normalized"],
        "title": record.get("title", ""),
        "tags": record.get("tags", []),
        "is_troubleshooting": bool(record.get("is_troubleshooting", False)),
        "paired_document_id": record.get("paired_document_id", ""),
        "translation_status": record.get("translation_status", ""),
        "front_matter": record.get("front_matter", {}),
    }
    metadata["alignment_key"] = _alignment_page_key(record)
    if alignment_metadata:
        metadata.update(alignment_metadata)
    return SourceDescriptor(
        canonical_url=str(record["canonical_url"]),
        repository_url=str(record["source_repository"]),
        product=product,  # type: ignore[arg-type]
        source_tier="official",
        language=_language(str(record.get("language") or "en")),  # type: ignore[arg-type]
        product_version=_version(record),
        commit_sha=commit_sha,
        license_id=LICENSE_IDS[product],
        license_url=_license_url(str(record["source_repository"]), commit_sha, license_path),
        content_sha256=str(record["sha256_normalized"]),
        metadata=metadata,
    )


def _normalize_record(
    corpus_dir: Path,
    record: dict[str, Any],
    normalizers: Any,
) -> PreparedRecord:
    _normalized_path, content = _verify_record(corpus_dir, record)
    kind = _kind(str(record["product"]), str(record["source_path"]))
    document = DocumentInput(path=str(record["source_path"]), kind=kind, content=content)  # type: ignore[arg-type]
    context = NormalizationContext(
        product=str(record["product"]),
        language=_language(str(record.get("language") or "en")),
        product_version=_version(record),
        document_path=document.path,
    )
    sections = normalizers.for_kind(kind).normalize(document, context)
    return PreparedRecord(content=content, kind=kind, sections=sections)


def _pair_section_alignment(
    left: list[NormalizedSection], right: list[NormalizedSection]
) -> tuple[dict[str, str], dict[str, str], dict[str, float], dict[str, float], str]:
    """Build a symmetric, conservative mapping for one manifest pair.

    Equal section cardinality plus similar heading-level structure is a strong
    signal for translated Markdown pages, so positions are paired and given a
    confidence based on heading-level agreement.  When cardinality differs or
    structure diverges, positional pairing would shift evidence; only unique,
    exactly shared anchors are paired.
    """

    left_map: dict[str, str] = {}
    right_map: dict[str, str] = {}
    left_confidence: dict[str, float] = {}
    right_confidence: dict[str, float] = {}
    same_heading_levels = 0
    if len(left) == len(right):
        same_heading_levels = sum(
            left_section.metadata.get("heading_level")
            == right_section.metadata.get("heading_level")
            for left_section, right_section in zip(left, right, strict=True)
        )
    levels_are_structurally_similar = len(left) == len(right) and (
        not left or same_heading_levels / len(left) >= 0.9
    )
    if len(left) == len(right) and levels_are_structurally_similar:
        strategy = "paired_position"
        for index, (left_section, right_section) in enumerate(zip(left, right, strict=True)):
            key = f"position:{index}"
            left_map[left_section.anchor] = key
            right_map[right_section.anchor] = key
            if left_section.anchor == right_section.anchor:
                confidence = 1.0
            elif (
                left_section.metadata.get("heading_level")
                == right_section.metadata.get("heading_level")
            ):
                confidence = 0.78
            else:
                confidence = 0.65
            left_confidence[left_section.anchor] = confidence
            right_confidence[right_section.anchor] = confidence
        return left_map, right_map, left_confidence, right_confidence, strategy

    strategy = "paired_exact_anchor"
    left_anchors: dict[str, list[str]] = defaultdict(list)
    right_anchors: dict[str, list[str]] = defaultdict(list)
    for section in left:
        left_anchors[section.anchor].append(section.anchor)
    for section in right:
        right_anchors[section.anchor].append(section.anchor)
    for anchor in sorted(set(left_anchors) & set(right_anchors)):
        if len(left_anchors[anchor]) != 1 or len(right_anchors[anchor]) != 1:
            continue
        key = f"anchor:{anchor}"
        left_map[anchor] = key
        right_map[anchor] = key
        left_confidence[anchor] = 1.0
        right_confidence[anchor] = 1.0
    return left_map, right_map, left_confidence, right_confidence, strategy


def _prepare_bilingual_alignment(
    corpus_dir: Path,
    records: list[dict[str, Any]],
    normalizers: Any,
) -> tuple[dict[str, dict[str, Any]], dict[str, PreparedRecord]]:
    """Normalize paired Kubernetes pages once and prepare symmetric metadata."""

    by_id = {str(record["document_id"]): record for record in records}
    alignment_metadata: dict[str, dict[str, Any]] = {}
    prepared: dict[str, PreparedRecord] = {}
    visited: set[str] = set()
    for record in records:
        document_id = str(record["document_id"])
        pair_id = str(record.get("paired_document_id") or "")
        if (
            str(record.get("product")) != "kubernetes"
            or not pair_id
            or pair_id not in by_id
            or document_id in visited
        ):
            continue
        pair = by_id[pair_id]
        if str(pair.get("product")) != "kubernetes":
            continue
        visited.update({document_id, pair_id})
        current = _normalize_record(corpus_dir, record, normalizers)
        counterpart = _normalize_record(corpus_dir, pair, normalizers)
        prepared[document_id] = current
        prepared[pair_id] = counterpart
        (
            current_map,
            counterpart_map,
            current_confidence,
            counterpart_confidence,
            strategy,
        ) = _pair_section_alignment(current.sections, counterpart.sections)
        pair_metadata = {
            "alignment_pair_document_id": pair_id,
            "alignment_strategy": strategy,
            "section_alignment": current_map,
            "section_alignment_confidence": current_confidence,
        }
        counterpart_metadata = {
            "alignment_pair_document_id": document_id,
            "alignment_strategy": strategy,
            "section_alignment": counterpart_map,
            "section_alignment_confidence": counterpart_confidence,
        }
        alignment_metadata[document_id] = pair_metadata
        alignment_metadata[pair_id] = counterpart_metadata
    return alignment_metadata, prepared


def _decorate_sections(
    source: SourceDescriptor,
    sections: list[NormalizedSection],
    record: dict[str, Any],
) -> list[NormalizedSection]:
    metadata = {
        "normalization_version": NORMALIZATION_VERSION,
        "document_id": record["document_id"],
        "source_path": record["source_path"],
        "original_path": record["original_path"],
        "normalized_path": record["normalized_path"],
        "paired_document_id": record.get("paired_document_id", ""),
        "translation_status": record.get("translation_status", ""),
        "tags": record.get("tags", []),
        "is_troubleshooting": bool(record.get("is_troubleshooting", False)),
    }
    for key in ("alignment_key", "alignment_pair_document_id", "alignment_strategy"):
        if key in source.metadata:
            metadata[key] = source.metadata[key]
    return [
        section.model_copy(update={"metadata": {**section.metadata, **metadata}})
        for section in sections
    ]


async def _has_current_lightrag_job(
    database: Database,
    source_version_id: str,
    client: LightRAGClient,
    track_presence: dict[str, frozenset[str] | None],
    expected_file_sources: list[str] | None = None,
) -> bool:
    """Return whether a recorded job is still represented by this index.

    ``ingestion_jobs`` lives in the application volume while LightRAG data can
    be switched to a new named volume.  A successful row from the old volume
    must not suppress indexing into the new, empty volume.  Track status is
    cached because many source versions share one batched submission.

    ``None`` means the current server could not be checked.  In that case we
    fail closed and keep the old idempotency behavior; operators can use
    ``--force-lightrag`` when the server is known to have been rebuilt.  A
    cached set of file sources is used instead of a single boolean because one
    LightRAG track commonly contains multiple source versions.
    """
    rows = database.fetch_all(
        "SELECT lightrag_track_id FROM ingestion_jobs "
        "WHERE source_version_id = ? AND status NOT IN ('failed', 'failure', 'stale')",
        (source_version_id,),
    )
    for row in rows:
        track_id = str(row["lightrag_track_id"] or "")
        if not track_id:
            continue
        if track_id not in track_presence:
            try:
                payload = await client.track_status(track_id)
            except (LightRAGError, httpx.HTTPError, OSError):
                track_presence[track_id] = None
            else:
                total_count = payload.get("total_count")
                documents = payload.get("documents")
                actual_file_sources = (
                    frozenset(
                        str(document.get("file_path"))
                        for document in documents
                        if isinstance(document, dict) and document.get("file_path")
                    )
                    if isinstance(documents, list)
                    else None
                )
                if actual_file_sources is None:
                    has_documents = (
                        isinstance(total_count, int)
                        and not isinstance(total_count, bool)
                        and total_count > 0
                    )
                    track_presence[track_id] = None if has_documents else frozenset()
                else:
                    track_presence[track_id] = actual_file_sources
                if track_presence[track_id] == frozenset():
                    # A 200 response with no documents means this track belongs
                    # to another LightRAG workspace/volume (or was cleared after
                    # a restart). Keep the audit row, but do not query it again
                    # on every future import.
                    database.execute(
                        "UPDATE ingestion_jobs SET status='stale', updated_at=CURRENT_TIMESTAMP "
                        "WHERE source_version_id = ? AND lightrag_track_id = ?",
                        (source_version_id, track_id),
                    )
        cached_sources = track_presence[track_id]
        if cached_sources is None:
            return True
        if expected_file_sources is None:
            if cached_sources:
                return True
        elif set(expected_file_sources).issubset(cached_sources):
            return True
    return False


async def _recover_ambiguous_submission(
    client: LightRAGClient, file_sources: list[str]
) -> LightRAGTrackResponse | None:
    """Recover a batch accepted before its HTTP response was lost."""
    finder = getattr(client, "find_document_tracks", None)
    if not callable(finder):
        return None
    try:
        async with asyncio.timeout(10.0):
            found = await finder(file_sources)
    except (LightRAGError, httpx.HTTPError, OSError, TimeoutError):
        return None
    if set(found) != set(file_sources):
        return None
    track_ids = set(found.values())
    if len(track_ids) != 1:
        raise RuntimeError(
            "LightRAG accepted only part of an import batch or split it across tracks; "
            "inspect track status before resuming"
        )
    return LightRAGTrackResponse(track_id=next(iter(track_ids)), status="queued")


def _source_version_id(source: SourceDescriptor) -> str:
    source_id = stable_id("src", source.product, source.canonical_url)
    return stable_id(
        "ver",
        source_id,
        source.language,
        source.product_version,
        source.commit_sha,
        source.content_sha256,
    )


def _existing_sections(database: Database, source_version_id: str) -> list[tuple[str, str]]:
    rows = database.fetch_all(
        "SELECT title, content, file_source FROM sections "
        "WHERE source_version_id = ? ORDER BY rowid",
        (source_version_id,),
    )
    return [(f"# {row['title']}\n\n{row['content']}", str(row["file_source"])) for row in rows]


def _sections_are_current(database: Database, source_version_id: str) -> bool:
    row = database.fetch_one(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN json_extract(metadata_json, '$.normalization_version') = ?
                        THEN 1 ELSE 0 END) AS current_count
        FROM sections
        WHERE source_version_id = ?
        """,
        (NORMALIZATION_VERSION, source_version_id),
    )
    return bool(row and int(row["total"] or 0) > 0 and row["total"] == row["current_count"])


def _sections_missing_from_known_tracks(
    database: Database,
    source_version_id: str,
    sections: list[tuple[str, str]],
    track_presence: dict[str, frozenset[str] | None],
) -> list[tuple[str, str]]:
    """Drop file sources already accepted by a known LightRAG track.

    A timed-out import can leave a source split between an acknowledged track
    and the in-memory tail.  Re-submitting the acknowledged file sources would
    produce a 409, so only filter when every recorded track was successfully
    inspected.  If any track is unavailable, returning the complete list keeps
    the fail-closed behavior and lets the ambiguous-submission recovery path
    decide what to do.
    """
    rows = database.fetch_all(
        "SELECT lightrag_track_id FROM ingestion_jobs "
        "WHERE source_version_id = ? AND status NOT IN ('failed', 'failure', 'stale')",
        (source_version_id,),
    )
    track_ids = {str(row["lightrag_track_id"] or "") for row in rows} - {""}
    if not track_ids or any(track_id not in track_presence for track_id in track_ids):
        return sections
    if any(track_presence[track_id] is None for track_id in track_ids):
        return sections
    indexed_sources = set().union(
        *(track_presence[track_id] or frozenset() for track_id in track_ids)
    )
    return [section for section in sections if section[1] not in indexed_sources]


async def _flush(
    database: Database,
    client: LightRAGClient,
    pending: list[PendingText],
    chunking: dict[str, object],
    retries: int = 0,
) -> str | None:
    if not pending:
        return None
    texts = [item.text for item in pending]
    file_sources = [item.file_source for item in pending]
    response = None
    for attempt in range(retries + 1):
        try:
            response = await client.insert_texts(texts, file_sources, chunking)
            break
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
            recovered = await _recover_ambiguous_submission(client, file_sources)
            if recovered is not None:
                response = recovered
                break
            if attempt >= retries:
                raise RuntimeError(
                    "LightRAG did not acknowledge the batch after "
                    f"{retries + 1} attempts; keep this import resumable and rerun it"
                ) from exc
            delay = min(30.0, 2.0**attempt)
            print(
                f"[vector retry] attempt={attempt + 1}/{retries} "
                f"reason={type(exc).__name__} sleep={delay:g}s documents={len(pending)}",
                flush=True,
            )
            await asyncio.sleep(delay)
        except LightRAGError as exc:
            if exc.status_code == 409:
                recovered = await _recover_ambiguous_submission(client, file_sources)
                if recovered is not None:
                    response = recovered
                    break
            retryable = exc.status_code == 429 or (
                exc.status_code is not None and exc.status_code >= 500
            )
            if not retryable or attempt >= retries:
                raise
            delay = min(30.0, 2.0**attempt)
            print(
                f"[vector retry] attempt={attempt + 1}/{retries} "
                f"reason=HTTP_{exc.status_code} sleep={delay:g}s documents={len(pending)}",
                flush=True,
            )
            await asyncio.sleep(delay)
    if response is None:  # pragma: no cover - every loop path either returns or raises
        raise RuntimeError("LightRAG batch submission returned no response")
    track_id = response.track_id or stable_id(
        "track", *(sorted({item.source_version_id for item in pending})), json.dumps(chunking)
    )
    now = datetime.now(UTC).isoformat()
    for source_version_id in sorted({item.source_version_id for item in pending}):
        job_id = stable_id("job", source_version_id, track_id)
        database.execute(
            """
            INSERT OR REPLACE INTO ingestion_jobs(
                id, source_version_id, lightrag_track_id, status, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (job_id, source_version_id, track_id, response.status or "queued", now),
        )
    print(
        f"[vector queued] track_id={track_id} documents={len(pending)}",
        flush=True,
    )
    return track_id


def _print_import_progress(
    index: int,
    total: int,
    imported: int,
    skipped: int,
    sections_count: int,
    progress_every: int,
) -> None:
    if index == 1 or index == total or index % progress_every == 0:
        print(
            f"[import {index}/{total}] imported={imported} skipped={skipped} "
            f"sections={sections_count}",
            flush=True,
        )


async def run(args: argparse.Namespace) -> dict[str, int]:
    corpus_dir = args.corpus_dir.resolve()
    records = load_manifest(corpus_dir / "manifest.jsonl")
    records = select_records(records, args)
    if args.limit:
        records = records[: args.limit]

    print(
        f"[import start] records={len(records)} database={args.database.resolve()} "
        f"lightrag={'disabled' if args.skip_lightrag else args.lightrag_url}",
        flush=True,
    )

    database = Database(args.database.resolve())
    database.migrate()
    terminology_path = Path("configs/terminology.yaml")
    if not terminology_path.is_file():
        terminology_path = ROOT / "configs" / "terminology.yaml"
    terminology = TerminologyGuard.load(terminology_path) if terminology_path.is_file() else None
    entity_index = EntityIndex(database, HybridEntityExtractor(terminology))
    registry = SourceRegistry(database, MixedTokenizer().to_fts, entity_index)
    normalizers = default_registry()
    alignment_metadata, prepared_records = _prepare_bilingual_alignment(
        corpus_dir, records, normalizers
    )
    alignment = AlignmentService()
    chunk_policy = ChunkPolicy()
    client = None
    if not args.skip_lightrag:
        client = LightRAGClient(
            LightRAGSettings(
                base_url=args.lightrag_url,
                api_key=args.api_key or None,
                timeout_seconds=args.lightrag_timeout,
                require_cloud_native_extension=False,
            )
        )

    pending: dict[str, list[PendingText]] = defaultdict(list)
    payloads: dict[str, dict[str, object]] = {}
    queued_source_versions: set[str] = set()
    track_presence: dict[str, frozenset[str] | None] = {}
    imported = 0
    skipped = 0
    sections_count = 0
    tracks = 0
    completed = False
    try:
        for index, record in enumerate(records, 1):
            document_id = str(record["document_id"])
            prepared = prepared_records.get(document_id)
            if prepared is None:
                _normalized_path, content = _verify_record(corpus_dir, record)
                kind = _kind(str(record["product"]), str(record["source_path"]))
            else:
                content = prepared.content
                kind = prepared.kind
            source = _source_descriptor(record, alignment_metadata.get(document_id))
            source_version_id = _source_version_id(source)
            registry.register_document(source)
            existing = _existing_sections(database, source_version_id)
            if existing and not args.refresh_sections:
                if not _sections_are_current(database, source_version_id):
                    raise RuntimeError(
                        f"Source version {source_version_id} has legacy sections; "
                        "rerun with --refresh-sections --skip-lightrag before indexing"
                    )
                imported += 1
                sections_count += len(existing)
                if client is not None:
                    should_submit = source_version_id not in queued_source_versions and (
                        args.force_lightrag
                        or not await _has_current_lightrag_job(
                            database,
                            source_version_id,
                            client,
                            track_presence,
                            [file_source for _text, file_source in existing],
                        )
                    )
                    if not should_submit:
                        skipped += 1
                    else:
                        queued_source_versions.add(source_version_id)
                        policy = chunk_policy.choose(kind)  # type: ignore[arg-type]
                        key = json.dumps(policy.as_api_payload(), sort_keys=True)
                        payloads[key] = policy.as_api_payload()
                        sections_to_queue = _sections_missing_from_known_tracks(
                            database, source_version_id, existing, track_presence
                        )
                        pending[key].extend(
                            PendingText(
                                source_version_id=source_version_id,
                                text=text,
                                file_source=file_source,
                            )
                            for text, file_source in sections_to_queue
                        )
                _print_import_progress(
                    index,
                    len(records),
                    imported,
                    skipped,
                    sections_count,
                    args.progress_every,
                )
                continue

            if prepared is None:
                document = DocumentInput(
                    path=str(record["source_path"]),
                    kind=kind,  # type: ignore[arg-type]
                    content=content,
                )
                context = NormalizationContext(
                    product=source.product,
                    language=source.language,
                    product_version=source.product_version,
                    document_path=document.path,
                )
                sections = normalizers.for_kind(kind).normalize(  # type: ignore[arg-type]
                    document, context
                )
            else:
                sections = prepared.sections
            sections = _decorate_sections(source, sections, record)
            persisted = registry.persist(
                source,
                alignment.decorate(source, sections),
                replace=bool(existing and args.refresh_sections),
            )
            imported += 1
            sections_count += len(sections)

            should_submit = client is not None
            if should_submit and persisted.source_version_id in queued_source_versions:
                skipped += 1
                should_submit = False
            if (
                should_submit
                and client is not None
                and not args.force_lightrag
                and await _has_current_lightrag_job(
                    database,
                    persisted.source_version_id,
                    client,
                    track_presence,
                    persisted.file_sources,
                )
            ):
                skipped += 1
                should_submit = False
            if should_submit and client is not None:
                queued_source_versions.add(persisted.source_version_id)
                policy = chunk_policy.choose(kind)  # type: ignore[arg-type]
                key = json.dumps(policy.as_api_payload(), sort_keys=True)
                payloads[key] = policy.as_api_payload()
                sections_to_queue = _sections_missing_from_known_tracks(
                    database,
                    persisted.source_version_id,
                    [
                        (f"# {section.title}\n\n{section.content}", file_source)
                        for section, file_source in zip(
                            sections, persisted.file_sources, strict=True
                        )
                    ],
                    track_presence,
                )
                for text, file_source in sections_to_queue:
                    pending[key].append(
                        PendingText(
                            source_version_id=persisted.source_version_id,
                            text=text,
                            file_source=file_source,
                        )
                    )
                while len(pending[key]) >= args.batch_size:
                    batch = pending[key][: args.batch_size]
                    if await _flush(
                        database, client, batch, payloads[key], args.lightrag_retries
                    ):
                        del pending[key][: args.batch_size]
                        tracks += 1

            _print_import_progress(
                index,
                len(records),
                imported,
                skipped,
                sections_count,
                args.progress_every,
            )
        completed = True
    finally:
        if client is not None:
            try:
                if completed:
                    for key, items in pending.items():
                        while items:
                            batch = items[: args.batch_size]
                            if await _flush(
                                database, client, batch, payloads[key], args.lightrag_retries
                            ):
                                del items[: args.batch_size]
                                tracks += 1
                else:
                    remaining = sum(len(items) for items in pending.values())
                    if remaining:
                        print(
                            f"[vector pending] documents={remaining}; rerun the same command "
                            "to resume after the LightRAG failure",
                            flush=True,
                        )
            finally:
                await client.close()

    return {
        "records": len(records),
        "imported": imported,
        "skipped": skipped,
        "sections": sections_count,
        "tracks": tracks,
    }


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    summary = asyncio.run(run(args))
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
