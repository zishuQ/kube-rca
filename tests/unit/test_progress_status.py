from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from cloud_diag.api.routes_ingest import _status_count

_SCRIPT = Path(__file__).parents[2] / "scripts" / "show_progress.py"
_SPEC = importlib.util.spec_from_file_location("show_progress", _SCRIPT)
assert _SPEC and _SPEC.loader
progress = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = progress
_SPEC.loader.exec_module(progress)


def test_track_status_accepts_enum_qualified_status_names() -> None:
    total, processed, failed, counts = progress._status_counts(
        {
            "total_count": 100,
            "status_summary": {
                "docstatus.processed": 91,
                "DocStatus.FAILED": 2,
                "pending": 7,
            },
        }
    )

    assert (total, processed, failed) == (100, 91, 2)
    assert counts == {"processed": 91, "failed": 2, "pending": 7}


def test_ingestion_route_accepts_enum_qualified_status_names() -> None:
    summary = {"docstatus.processed": 9, "PROCESSED": 2, "DocStatus.FAILED": 1}

    assert _status_count(summary, "processed") == 11
    assert _status_count(summary, "failed") == 1
