from __future__ import annotations

from cloud_diag.api.routes_ingest import _status_count


def test_ingestion_status_normalizes_qualified_enum_names() -> None:
    summary = {"docstatus.processed": 9, "PROCESSED": 2, "DocStatus.FAILED": 1}
    assert _status_count(summary, "processed") == 11
    assert _status_count(summary, "failed") == 1
