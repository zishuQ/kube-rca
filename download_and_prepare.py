#!/usr/bin/env python3
"""Download and prepare the official cloud-native documentation corpus.

The downloader deliberately uses Git sparse checkouts instead of scraping the
rendered documentation sites.  It is safe to run repeatedly: an existing,
valid checkout is reused, while ``--clean`` is the explicit full rebuild.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse, urlunparse

try:
    import yaml
except ImportError:  # pragma: no cover - reported with a useful message below
    yaml = None

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover - tiny fallback for minimal installs
    def tqdm(iterable: Iterable[Any], **_: Any) -> Iterable[Any]:
        return iterable


ROOT = Path(__file__).resolve().parent
REPOS_DIR = ROOT / "workspace" / "repos"
CORPUS_DIR = ROOT / "corpus"
ARCHIVE_PATH = ROOT / "cloudnative_rag_corpus.zip"
ALLOWED_EXTENSIONS = {".md", ".mdx", ".yaml", ".yml", ".json", ".toml", ".txt"}
LICENSE_NAMES = {"license", "license.md", "license.txt"}

SOURCES: dict[str, dict[str, Any]] = {
    "kubernetes": {
        "repo": "https://github.com/kubernetes/website.git",
        "paths": [
            "content/en/docs",
            "content/zh-cn/docs",
            "content/en/examples",
            "content/zh-cn/examples",
            "LICENSE",
        ],
        "language": "en",
    },
}

TROUBLESHOOTING_TAGS: dict[str, set[str]] = {
    "kubernetes": {
        "pod", "deployment", "scheduling", "probe", "networking", "dns", "service",
        "ingress", "storage", "pvc", "node", "resource", "logging", "image", "security",
    },
}


def log(message: str) -> None:
    print(message, flush=True)


def run_git(
    args: list[str],
    cwd: Path | None = None,
    *,
    retries: int = 1,
    cleanup_on_failure: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run Git with inherited stdout/stderr so native progress is visible."""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return subprocess.run(args, cwd=cwd, check=True, text=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            last_error = exc
            if cleanup_on_failure is not None and cleanup_on_failure.exists():
                # A failed clone can leave a partial work tree behind. Remove
                # it before retrying so the next clone is a clean operation.
                shutil.rmtree(cleanup_on_failure, ignore_errors=True)
            if attempt < retries:
                log(f"Git command failed (attempt {attempt}/{retries}); retrying in {attempt}s...")
                time.sleep(attempt)
    assert last_error is not None
    raise last_error


def is_valid_checkout(path: Path) -> bool:
    if not (path / ".git").exists():
        return False
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=path,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return result.stdout.strip().lower() == "true"


def ensure_checkout(name: str, config: dict[str, Any], *, clean: bool = False) -> Path:
    REPOS_DIR.mkdir(parents=True, exist_ok=True)
    destination = REPOS_DIR / name
    if clean and destination.exists():
        shutil.rmtree(destination)
    if destination.exists() and not is_valid_checkout(destination):
        log(f"{destination} is not a valid Git work tree; removing the residue.")
        shutil.rmtree(destination)
    if not destination.exists():
        run_git(
            [
                "git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
                "--progress", config["repo"], str(destination),
            ],
            retries=3,
            cleanup_on_failure=destination,
        )
    run_git(["git", "sparse-checkout", "init", "--cone"], cwd=destination, retries=3)
    # ``--cone`` rejects a root-level file such as LICENSE on newer Git
    # versions.  ``--skip-checks`` keeps the requested paths exact while
    # retaining cone mode for the directory selections.
    run_git(["git", "sparse-checkout", "set", "--skip-checks", *config["paths"]], cwd=destination, retries=3)
    return destination


def commit_sha(repo: Path) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def iter_source_files(repo: Path, paths: list[str]) -> Iterable[Path]:
    for selected in paths:
        path = repo / selected
        if path.is_file():
            if path.name.lower() in LICENSE_NAMES or path.suffix.lower() in ALLOWED_EXTENSIONS:
                yield path
            continue
        if not path.is_dir():
            continue
        for candidate in sorted(path.rglob("*")):
            if not candidate.is_file():
                continue
            if candidate.name.lower() in LICENSE_NAMES or candidate.suffix.lower() in ALLOWED_EXTENSIONS:
                yield candidate


def copy_raw(name: str, repo: Path, paths: list[str]) -> list[Path]:
    destination = CORPUS_DIR / "raw" / name
    destination.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    source_files = list(dict.fromkeys(iter_source_files(repo, paths)))
    for source in tqdm(source_files, desc=f"Copying {name} raw files", unit="file"):
        relative = source.relative_to(repo)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        files.append(target)
    return files


def copy_license(name: str, repo: Path) -> Path | None:
    source = repo / "LICENSE"
    if not source.is_file():
        return None
    destination = CORPUS_DIR / "licenses" / f"{name}-LICENSE"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return destination


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.DOTALL)
    if not match:
        return {}, text
    raw = match.group(1)
    if yaml is None:
        return {}, text
    try:
        data = yaml.safe_load(raw) or {}
    except Exception:
        return {}, text
    return (data if isinstance(data, dict) else {}), text[match.end() :]


def _shortcode_attr(tag: str, name: str) -> str | None:
    match = re.search(rf"\b{name}\s*=\s*[\"']([^\"']+)[\"']", tag)
    return match.group(1).strip() if match else None


def clean_shortcodes(text: str, source_path: Path, raw_root: Path) -> str:
    # Preserve the visible label carried by glossary_tooltip.
    text = re.sub(
        r"\{\{[<%]\s*glossary_tooltip\b([^>%]*)[>%]\}\}(.*?)\{\{[<%]\s*/glossary_tooltip\s*[>%]\}\}",
        lambda match: _shortcode_attr(match.group(1), "text") or match.group(2).strip(),
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    def heading(match: re.Match[str]) -> str:
        level = _shortcode_attr(match.group(1), "level") or _shortcode_attr(match.group(1), "depth") or "2"
        try:
            level_int = max(1, min(6, int(level)))
        except ValueError:
            level_int = 2
        return f"{'#' * level_int} {match.group(2).strip()}\n"

    text = re.sub(
        r"\{\{[<%]\s*heading\b([^>%]*)[>%]\}\}(.*?)\{\{[<%]\s*/heading\s*[>%]\}\}",
        heading,
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    def code_sample(match: re.Match[str]) -> str:
        tag = match.group(1)
        reference = _shortcode_attr(tag, "file") or _shortcode_attr(tag, "path") or _shortcode_attr(tag, "name")
        if not reference:
            return match.group(0)
        relative_source = source_path.relative_to(raw_root).as_posix()
        candidates = [(source_path.parent / reference).resolve(), raw_root / reference.lstrip("/")]
        # Kubernetes docs refer to examples by their path below the matching
        # language's ``content/<lang>/examples`` tree.
        language_match = re.match(r"content/([^/]+)/docs(?:/|$)", relative_source)
        if language_match:
            language = language_match.group(1)
            candidates.append(raw_root / f"content/{language}/examples" / reference.lstrip("/"))
            candidates.append(raw_root / f"content/{language}" / reference.lstrip("/"))
        for candidate in candidates:
            candidate = candidate.resolve()
            try:
                candidate.relative_to(raw_root.resolve())
            except ValueError:
                continue
            if candidate.is_file():
                suffix = _shortcode_attr(tag, "language") or candidate.suffix.lstrip(".") or "text"
                return f"\n```{suffix}\n{read_text(candidate).rstrip()}\n```\n"
        return f"\n[code sample: {reference}]\n"

    text = re.sub(r"\{\{[<%]\s*code_sample\b([^>%]*)[>%]\}\}", code_sample, text, flags=re.IGNORECASE)
    # Generic shortcodes: retain inner text and remove only presentation tags.
    text = re.sub(r"\{\{[<%]\s*/?[^>%]+[>%]\}\}", "", text)
    text = re.sub(r"\{\{\s*[^}]+\s*\}\}", "", text)
    # HTML comments are presentation metadata, not document content.
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def canonical_for(product: str, relative: str) -> str:
    relative = relative.replace("\\", "/")
    if product == "kubernetes":
        match = re.match(r"content/(en|zh-cn)/(docs|examples)/(.*)", relative)
        if match:
            language, section, tail = match.groups()
            tail = re.sub(r"\.(md|mdx)$", "", tail)
            prefix = "https://kubernetes.io" if language == "en" else "https://kubernetes.io/zh-cn"
            return f"{prefix}/{section}/{tail}".rstrip("/") + "/"
    if product == "helm":
        match = re.match(r"i18n/[^/]+/docusaurus-plugin-content-docs/version-3/(.*)", relative)
        if match:
            tail = re.sub(r"\.(md|mdx)$", "", match.group(1))
            return f"https://helm.sh/docs/v3/{tail}".rstrip("/") + "/"
        match = re.match(r"(?:versioned_docs/version-(3))/(.*)", relative)
        if match:
            tail = re.sub(r"\.(md|mdx)$", "", match.group(2))
            return f"https://helm.sh/docs/v3/{tail}".rstrip("/") + "/"
        match = re.match(r"docs/(.*)", relative)
        if match:
            tail = re.sub(r"\.(md|mdx)$", "", match.group(1))
            return f"https://helm.sh/docs/{tail}".rstrip("/") + "/"
    if product == "docker":
        match = re.match(r"content/(.*)", relative)
        if match:
            tail = re.sub(r"\.(md|mdx)$", "", match.group(1))
            return f"https://docs.docker.com/{tail}".rstrip("/") + "/"
    return f"https://github.com/{'kubernetes/website' if product == 'kubernetes' else 'helm/helm-www' if product == 'helm' else 'docker/docs'}/blob/HEAD/{relative}"


def normalize_links(text: str, canonical_url: str) -> str:
    def replace(match: re.Match[str]) -> str:
        label, target = match.group(1), match.group(2).strip()
        if not target or target.startswith(("#", "/", "http://", "https://", "mailto:")):
            return match.group(0)
        parsed = urlparse(target)
        if parsed.scheme or parsed.netloc:
            return match.group(0)
        joined = urljoin(canonical_url, target)
        parsed_joined = urlparse(joined)
        if re.search(r"\.(?:md|mdx)$", parsed_joined.path, re.IGNORECASE):
            parsed_joined = parsed_joined._replace(
                path=re.sub(r"\.(?:md|mdx)$", "", parsed_joined.path, flags=re.IGNORECASE).rstrip("/") + "/"
            )
        return f"[{label}]({urlunparse(parsed_joined)})"

    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", replace, text)


def language_for(product: str, relative: str) -> str:
    if product == "kubernetes":
        if relative.startswith("content/zh-cn/"):
            return "zh-cn"
        return "en"
    if product == "docker":
        return "en"
    if "/i18n/" in f"/{relative}" or relative.startswith("i18n/"):
        # Match the locale directory, not arbitrary filename text such as
        # ``cncf`` in an English blog slug.
        return "zh-cn" if re.match(r"^i18n/(?:zh|zh-CN|zh-cn)(?:/|$)", relative) else "en"
    return "en"


def version_for(product: str, relative: str) -> str:
    if product == "helm":
        if re.match(r"^i18n/[^/]+/docusaurus-plugin-content-docs/version-3(?:/|$)", relative):
            return "helm-v3"
        return "helm-v3" if relative.startswith("versioned_docs/version-3/") else "helm-v4"
    return ""


def chinese_ratio(text: str) -> float:
    visible = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    chars = [char for char in visible if not char.isspace()]
    if not chars:
        return 0.0
    return sum("\u4e00" <= char <= "\u9fff" for char in chars) / len(chars)


def translation_status(product: str, relative: str, text: str, language: str) -> str:
    if product != "helm" or language != "zh-cn":
        return ""
    ratio = chinese_ratio(text)
    if ratio >= 0.35:
        return "translated"
    if ratio >= 0.05:
        return "mixed"
    return "fallback_en"


def title_from(front_matter: dict[str, Any], text: str, path: Path) -> str:
    for key in ("title", "name", "linkTitle"):
        value = front_matter.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    match = re.search(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.MULTILINE)
    return match.group(1).strip("# ") if match else path.stem.replace("-", " ")


def tags_for(product: str, relative: str, text: str) -> list[str]:
    haystack = f"{relative} {text}".lower()
    return sorted(
        tag
        for tag in TROUBLESHOOTING_TAGS.get(product, set())
        if re.search(rf"\b{re.escape(tag)}\b", haystack)
    )


def paired_id(product: str, relative: str, raw_root: Path | None = None) -> str:
    if product != "kubernetes":
        return ""
    match = re.match(r"content/(en|zh-cn)/(docs)/(.*)", relative)
    if not match:
        return ""
    language, section, tail = match.groups()
    counterpart_language = "zh-cn" if language == "en" else "en"
    counterpart = f"content/{counterpart_language}/{section}/{tail}"
    if raw_root is not None and not (raw_root / counterpart).is_file():
        return ""
    return f"kubernetes:{counterpart}"


def source_url(product: str, relative: str, sha: str) -> str:
    repositories = {"kubernetes": "kubernetes/website", "helm": "helm/helm-www", "docker": "docker/docs"}
    return f"https://github.com/{repositories[product]}/blob/{sha}/{relative}"


def normalize_file(product: str, raw_path: Path, raw_root: Path, normalized_root: Path, sha: str) -> dict[str, Any]:
    relative = raw_path.relative_to(raw_root).as_posix()
    output = normalized_root / relative
    output.parent.mkdir(parents=True, exist_ok=True)
    original_text = read_text(raw_path)
    front_matter: dict[str, Any] = {}
    body = original_text
    if raw_path.suffix.lower() in {".md", ".mdx", ".txt"}:
        front_matter, body = parse_front_matter(original_text)
        body = clean_shortcodes(body, raw_path, raw_root)
        body = normalize_links(body, canonical_for(product, relative))
        body = re.sub(r"\n{3,}", "\n\n", body).strip() + "\n"
    else:
        body = original_text
    language = language_for(product, relative)
    version = version_for(product, relative)
    title = title_from(front_matter, body, raw_path)
    if not body.strip():
        # Front-matter-only pages still need an indexable normalized body;
        # provenance remains in the manifest while the title prevents a silent
        # empty chunk from entering the corpus.
        body = f"# {title}\n"
    output.write_text(body, encoding="utf-8", newline="\n")
    tags = tags_for(product, relative, body)
    return {
        "document_id": f"{product}:{relative}",
        "product": product,
        "source_repository": SOURCES[product]["repo"],
        "source_path": relative,
        "source_url": source_url(product, relative, sha),
        "canonical_url": canonical_for(product, relative),
        "commit_sha": sha,
        "language": language,
        "version": version,
        "title": title,
        "translation_status": translation_status(product, relative, body, language),
        "paired_document_id": paired_id(product, relative, raw_root),
        "license": "LICENSE",
        "original_path": (Path("raw") / product / relative).as_posix(),
        "normalized_path": (Path("normalized") / product / relative).as_posix(),
        "sha256_original": sha256(raw_path),
        "sha256_normalized": sha256(output),
        "tags": tags,
        "is_troubleshooting": bool(tags),
        "front_matter": front_matter,
    }


def prepare_product(product: str, repo: Path, sha: str) -> list[dict[str, Any]]:
    raw_root = CORPUS_DIR / "raw" / product
    normalized_root = CORPUS_DIR / "normalized" / product
    normalized_root.mkdir(parents=True, exist_ok=True)
    raw_files = list(iter_source_files(repo, SOURCES[product]["paths"]))
    records = []
    for raw_path in tqdm(raw_files, desc=f"Normalizing {product}", unit="file"):
        target = raw_root / raw_path.relative_to(repo)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(raw_path, target)
        records.append(normalize_file(product, target, raw_root, normalized_root, sha))
    return records


def write_outputs(records: list[dict[str, Any]]) -> None:
    manifest_path = CORPUS_DIR / "manifest.jsonl"
    manifest_path.write_text("".join(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n" for record in records), encoding="utf-8")
    collection_path = CORPUS_DIR / "collections" / "troubleshooting.jsonl"
    collection_path.parent.mkdir(parents=True, exist_ok=True)
    collection_path.write_text("".join(json.dumps({"document_id": record["document_id"], "product": record["product"], "tags": record["tags"], "source_path": record["source_path"]}, ensure_ascii=False, sort_keys=True, default=str) + "\n" for record in records if record["is_troubleshooting"]), encoding="utf-8")
    counts = Counter((record["product"], record["language"], record["version"]) for record in records)
    stats = {
        "documents": len(records),
        "bytes_original": sum((CORPUS_DIR / record["original_path"].removeprefix("corpus/")).stat().st_size for record in records),
        "bytes_normalized": sum((CORPUS_DIR / record["normalized_path"].removeprefix("corpus/")).stat().st_size for record in records),
        "by_product_language_version": {"|".join(key): value for key, value in sorted(counts.items())},
        "troubleshooting_documents": sum(record["is_troubleshooting"] for record in records),
    }
    (CORPUS_DIR / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    readme = """# Cloud-native RAG corpus

Generated from the official GitHub sources only (no rendered website HTML):

| Product | Repository | Selected content |
| --- | --- | --- |
| Kubernetes | `kubernetes/website` | English/Chinese docs and examples |

`raw/` preserves the selected Markdown, MDX, YAML, JSON, TOML, and TXT files.
`normalized/` removes presentation-only shortcodes while retaining headings,
lists, tables, code, warnings, links, and command output. The Git checkouts
live under `workspace/repos/` and are intentionally excluded from the archive.
`manifest.jsonl` is the provenance source of truth: it records commit SHA,
language, version, bilingual pairing, and both SHA-256 hashes.
`collections/troubleshooting.jsonl` contains references only;
it does not duplicate or delete source text.

```text
python download_and_prepare.py          # reuse checkouts and create the ZIP
python download_and_prepare.py --clean  # explicitly rebuild everything
python download_and_prepare.py --no-archive
python verify_corpus.py
```

Run verification before indexing or publishing `cloudnative_rag_corpus.zip`.
"""
    (CORPUS_DIR / "README.md").write_text(readme, encoding="utf-8")


def make_archive() -> Path:
    if ARCHIVE_PATH.exists():
        ARCHIVE_PATH.unlink()
    # Build the archive from the manifest rather than filtering directory names:
    # official documentation legitimately contains paths such as
    # ``content/manuals/build`` and ``content/manuals/build/cache``.
    archive_paths: set[Path] = set()
    manifest_path = CORPUS_DIR / "manifest.jsonl"
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        for field_name in ("original_path", "normalized_path"):
            relative = str(record[field_name]).removeprefix("corpus/")
            archive_paths.add(CORPUS_DIR / relative)
    archive_paths.update(
        path
        for path in (
            manifest_path,
            CORPUS_DIR / "collections" / "troubleshooting.jsonl",
            CORPUS_DIR / "stats.json",
            CORPUS_DIR / "README.md",
        )
        if path.is_file()
    )
    kubernetes_license = CORPUS_DIR / "licenses" / "kubernetes-LICENSE"
    if kubernetes_license.is_file():
        archive_paths.add(kubernetes_license)
    archive_paths = {path for path in archive_paths if path.is_file()}
    with zipfile.ZipFile(ARCHIVE_PATH, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in tqdm(sorted(archive_paths), desc="Packaging corpus", unit="file"):
            archive.write(path, (Path("corpus") / path.relative_to(CORPUS_DIR)).as_posix())
    return ARCHIVE_PATH


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", action="store_true", help="Remove cached repositories and corpus before rebuilding")
    parser.add_argument("--no-archive", action="store_true", help="Prepare and verify files without creating the ZIP")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.clean:
        for path in (REPOS_DIR, CORPUS_DIR, ARCHIVE_PATH):
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
    if yaml is None:
        print("PyYAML is required: install it with `uv sync` or `pip install PyYAML`", file=sys.stderr)
        return 2
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    all_records: list[dict[str, Any]] = []
    for index, (name, config) in enumerate(SOURCES.items(), start=1):
        log(f"[{index}/{len(SOURCES)}] {name.capitalize()} download progress")
        repo = ensure_checkout(name, config)
        sha = commit_sha(repo)
        copy_raw(name, repo, config["paths"])
        copy_license(name, repo)
        all_records.extend(prepare_product(name, repo, sha))
    write_outputs(all_records)
    log(f"Prepared {len(all_records)} documents")
    # Verification is a hard gate: never publish an archive with missing files
    # or stale hashes, including after an interrupted/resumed run.
    import verify_corpus

    try:
        verification = verify_corpus.verify(CORPUS_DIR)
    except (OSError, ValueError) as exc:
        log(f"CORPUS VERIFICATION FAILED\n{exc}")
        return 1
    log(f"CORPUS VERIFICATION PASSED ({verification['documents']} documents)")
    if not args.no_archive:
        archive = make_archive()
        log(f"ZIP: {archive} ({archive.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
