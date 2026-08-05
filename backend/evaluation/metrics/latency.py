"""Latency percentile statistics.

p50/p95 rather than a mean, because a mean hides exactly the tail behaviour a
reviewer waiting on a document experiences. Per-stage breakdown (OCR vs
extraction) is what makes a latency number actionable — see
docs/environment-report.md C2, where discovering that ~27.6 s of a ~28 s
pipeline was the OCR stage is what motivated the asynchronous job API.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LatencyStats:
    n: int
    mean_ms: float
    p50_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float


def latency_stats(values_ms: list[float]) -> LatencyStats | None:
    """Percentile statistics, or ``None`` for an empty sample.

    ``None`` rather than zeros: a stage that never ran (e.g. no documents
    reached extraction because every one failed at OCR) has no latency to
    report, and reporting 0 ms would misleadingly imply an instant stage.
    """
    if not values_ms:
        return None

    array = np.asarray(values_ms, dtype=float)
    return LatencyStats(
        n=len(values_ms),
        mean_ms=float(array.mean()),
        p50_ms=float(np.percentile(array, 50)),
        p95_ms=float(np.percentile(array, 95)),
        min_ms=float(array.min()),
        max_ms=float(array.max()),
    )
