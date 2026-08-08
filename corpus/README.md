# Cloud-native RAG corpus

Generated from the official GitHub sources only (no rendered website HTML):

| Product | Repository | Selected content |
| --- | --- | --- |
| Kubernetes | `kubernetes/website` | English/Chinese docs and examples |

`raw/` preserves the selected Markdown, MDX, YAML, JSON, TOML, and TXT files.
`normalized/` removes presentation-only shortcodes while retaining headings,
lists, tables, code, warnings, links, and command output. The Git checkouts
live under `workspace/repos/` and are intentionally excluded from the archive.
Any legacy Helm/Docker directories left in a local checkout are archival only;
they are not referenced by the active manifest or packaged archive.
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
