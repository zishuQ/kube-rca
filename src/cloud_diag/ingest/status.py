from __future__ import annotations

from typing import Literal

IngestionAggregateStatus = Literal[
    "processing",
    "completed",
    "failed",
    "partial_failed",
    "unknown",
    "cancelled",
    "query_failed",
]


def aggregate_ingestion_status(
    *,
    total: object,
    processed: object,
    failed: object,
    pending: object = 0,
    cancelled: object = 0,
    remote_available: bool = True,
) -> IngestionAggregateStatus:
    """Map local/remote counters onto a single terminal or in-flight status.

    Unknown or illegal counts are never reported as completed. A mixed terminal
    batch is `partial_failed` so polling can stop while failed items remain
    retryable.
    """

    if not remote_available:
        return "query_failed"
    numbers = _as_counts(total, processed, failed, pending, cancelled)
    if numbers is None:
        return "unknown"
    total_count, processed_count, failed_count, pending_count, cancelled_count = numbers
    if total_count == 0 and processed_count == 0 and failed_count == 0:
        return "unknown"
    finished = processed_count + failed_count + cancelled_count
    if pending_count > 0 or finished < total_count:
        return "processing"
    if cancelled_count == total_count:
        return "cancelled"
    if failed_count == 0 and processed_count == total_count:
        return "completed"
    if processed_count == 0 and failed_count == total_count:
        return "failed"
    if failed_count > 0 and finished >= total_count:
        return "partial_failed"
    return "processing"


def _as_counts(*values: object) -> tuple[int, int, int, int, int] | None:
    parsed: list[int] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        parsed.append(value)
    total, processed, failed, pending, cancelled = parsed
    if processed + failed + pending + cancelled > total and total > 0:
        return None
    return total, processed, failed, pending, cancelled
