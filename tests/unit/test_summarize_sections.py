from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

from cloud_diag.db.connection import Database

_SCRIPT = Path(__file__).parents[2] / "scripts" / "summarize_sections.py"
_SPEC = importlib.util.spec_from_file_location("summarize_sections", _SCRIPT)
assert _SPEC and _SPEC.loader
summarizer = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = summarizer
_SPEC.loader.exec_module(summarizer)


def _seed_section(database: Database) -> None:
    database.execute(
        """
        INSERT INTO sources(
            id, canonical_url, repository_url, product, source_tier,
            license_id, license_url
        ) VALUES ('src-1', 'https://kubernetes.io/a', 'https://github.com/kubernetes/website',
                  'kubernetes', 'official', 'CC-BY-4.0', 'https://kubernetes.io/license/')
        """
    )
    database.execute(
        """
        INSERT INTO source_versions(
            id, source_id, language, product_version, commit_sha,
            content_sha256, fetched_at
        ) VALUES ('ver-1', 'src-1', 'en', 'current', 'a', 'b', CURRENT_TIMESTAMP)
        """
    )
    database.execute(
        """
        INSERT INTO sections(
            id, source_version_id, anchor, title, content, content_sha256, file_source
        ) VALUES ('sec-1', 'ver-1', 'pod', 'Pod', 'A Pod runs containers.', 'sha-1', 'pod.md')
        """
    )


def test_summary_sidecar_is_idempotent_and_content_addressed(tmp_path: Path) -> None:
    database = Database(tmp_path / "summary.sqlite3")
    database.migrate()
    _seed_section(database)
    item = summarizer.SectionItem("sec-1", "Pod", "A Pod runs containers.", "sha-1")

    summarizer._persist(
        database,
        item,
        "ark",
        "ep-test",
        status="success",
        payload={"summary": "Pod runs containers."},
    )
    pending = summarizer._load_pending(
        database, "ark", "ep-test", force=False, limit=0
    )
    assert pending == []

    # Rotating an endpoint after a quota error must not redo sections that
    # already have a successful content-addressed result under the old model.
    pending = summarizer._load_pending(
        database, "ark", "ep-new", force=False, limit=0
    )
    assert pending == []

    changed = item.__class__(item.section_id, item.title, item.content + " Updated.", "sha-2")
    pending = summarizer._load_pending(
        database, "ark", "ep-test", force=False, limit=0
    )
    assert pending == []
    summarizer._persist(
        database,
        changed,
        "ark",
        "ep-test",
        status="success",
        payload={"summary": "Updated."},
    )
    row = database.fetch_one(
        "SELECT content_sha256, summary_json FROM section_summaries WHERE section_id = ?",
        ("sec-1",),
    )
    assert row and row["content_sha256"] == "sha-2"
    assert "Updated." in str(row["summary_json"])


async def test_duplicate_summary_inputs_share_one_provider_call(tmp_path: Path) -> None:
    database = Database(tmp_path / "summary-dedup.sqlite3")
    database.migrate()
    _seed_section(database)
    database.execute(
        """
        INSERT INTO sections(
            id, source_version_id, anchor, title, content, content_sha256, file_source
        ) VALUES ('sec-2', 'ver-1', 'pod-2', 'Pod', 'same', 'same-sha', 'pod-2.md')
        """
    )
    first = summarizer.SectionItem("sec-1", "Pod", "same", "same-sha")
    second = summarizer.SectionItem("sec-2", "Pod", "same", "same-sha")

    class Generator:
        calls = 0

        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            self.calls += 1
            return {"summary": "same"}

    generator = Generator()
    result = await summarizer._summarize_items(
        [first, second],
        generator,
        database,
        "ark",
        "ep-test",
        asyncio.Semaphore(1),
        1000,
    )

    assert result == "success"
    assert generator.calls == 1
    rows = database.fetch_all(
        "SELECT section_id FROM section_summaries ORDER BY section_id"
    )
    assert [str(row["section_id"]) for row in rows] == ["sec-1", "sec-2"]
