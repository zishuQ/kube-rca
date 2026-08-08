from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from cloud_diag.providers.models import ModelCallTrace

_active_trace: ContextVar[list[ModelCallTrace] | None] = ContextVar(
    "cloud_diag_model_trace", default=None
)


@contextmanager
def capture_model_calls() -> Iterator[list[ModelCallTrace]]:
    traces: list[ModelCallTrace] = []
    token = _active_trace.set(traces)
    try:
        yield traces
    finally:
        _active_trace.reset(token)


def record_model_call(trace: ModelCallTrace) -> None:
    collector = _active_trace.get()
    if collector is not None:
        collector.append(trace)
