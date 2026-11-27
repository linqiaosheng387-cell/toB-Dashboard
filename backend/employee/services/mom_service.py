"""Month-over-month (环比) percentages for the five employee metrics.

Both metric dictionaries are produced elsewhere by the same
``compute_metrics`` logic over time-aligned windows (see
``time_windows.comparison_windows``), so this module only turns two values
into a percentage. A percentage is ``None`` when the previous value is zero,
avoiding division by zero instead of showing a fake number.
"""
from decimal import Decimal

_PCT_QUANTUM = Decimal("0.1")
_METRIC_KEYS = (
    "taxi_employee_count",
    "ride_amount",
    "recharge_amount",
)


def _mom_pct(current, previous) -> Decimal | None:
    """Percent change of current versus previous (one decimal)."""
    if previous is None or Decimal(previous) == 0:
        return None
    pct = (Decimal(current) - Decimal(previous)) / Decimal(previous) * 100
    return pct.quantize(_PCT_QUANTUM)


def percentages(current_metrics: dict, previous_metrics: dict) -> dict:
    """Return the five month-over-month percentages from two metric dicts."""
    return {
        f"{key}_mom": _mom_pct(
            current_metrics[key], previous_metrics[key]
        )
        for key in _METRIC_KEYS
    }
