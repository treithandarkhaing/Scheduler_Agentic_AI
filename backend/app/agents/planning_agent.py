"""Window planning agent wrapping deterministic SOC-to-EOC date calculation."""
from __future__ import annotations

from datetime import date

from app.services.scheduling_engine import calculate_eoc


def plan_window(
    soc_date: date,
    duration_months: int | None = None,
    duration_days: int | None = None,
) -> tuple[date, date]:
    """Calculate scheduling window [SOC, EOC] inclusive using preserved formulas."""
    eoc = calculate_eoc(soc_date, duration_months=duration_months, duration_days=duration_days)
    return soc_date, eoc
