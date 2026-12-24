"""Division and percentage helpers that return None instead of failing on zero or missing values."""

from __future__ import annotations

import numpy as np


def safe_divide(numerator: float, denominator: float) -> float | None:
    if denominator == 0 or not np.isfinite(denominator) or not np.isfinite(numerator):
        return None
    return float(numerator / denominator)


def safe_pct_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None:
        return None
    if previous == 0 or not np.isfinite(current) or not np.isfinite(previous):
        return None
    return round(float(((current - previous) / abs(previous)) * 100.0), 2)
