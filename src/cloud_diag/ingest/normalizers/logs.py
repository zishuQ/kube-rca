from __future__ import annotations

import re

from cloud_diag.ingest.normalizers.base import BaseNormalizer, DocumentInput, NormalizationContext
from cloud_diag.provenance.models import NormalizedSection

_TIMESTAMP = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}[T ][0-9:.+-]+|\[[0-9T:.+Z -]+\])\s*"
)
_SIGNAL = re.compile(
    r"CrashLoopBackOff|OOMKilled|ReadinessProbe|LivenessProbe|Back-off|\bERROR\b|"
    r"\bFATAL\b|panic:|exception|failed|denied|timeout",
    re.IGNORECASE,
)


class LogsNormalizer(BaseNormalizer):
    kinds = frozenset({"logs"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        lines = document.content.replace("\r\n", "\n").splitlines()
        entries: list[list[str]] = []
        current: list[str] = []
        for line in lines:
            if _TIMESTAMP.match(line) and current:
                entries.append(current)
                current = []
            current.append(line)
        if current:
            entries.append(current)
        if not entries:
            return []

        signal_indices = [
            index for index, entry in enumerate(entries) if _SIGNAL.search("\n".join(entry))
        ]
        windows: list[tuple[int, int]] = []
        if signal_indices:
            for index in signal_indices[:50]:
                start, end = max(0, index - 4), min(len(entries), index + 6)
                if windows and start <= windows[-1][1]:
                    windows[-1] = (windows[-1][0], max(end, windows[-1][1]))
                else:
                    windows.append((start, end))
        else:
            windows = [
                (start, min(start + 30, len(entries)))
                for start in range(0, len(entries), 30)
            ]

        return [
            NormalizedSection(
                anchor=f"log-window-{index + 1}",
                title=f"Log evidence window {index + 1}",
                content="\n".join(line for entry in entries[start:end] for line in entry),
                metadata={
                    "kind": "logs",
                    "path": document.path,
                    "normalization_version": "v1",
                    "entry_start": start,
                    "entry_end": end,
                    "contains_signal": any(i in signal_indices for i in range(start, end)),
                },
            )
            for index, (start, end) in enumerate(windows)
        ]
