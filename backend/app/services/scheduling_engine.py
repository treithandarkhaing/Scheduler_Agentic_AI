"""Deterministic scheduling engine ported from Batch Scheduler (pdds_scheduler.py / course_scheduler.py).

All calculation formulas are preserved verbatim:
- EOC = SOC + duration_days - 1 calendar days (or add_months(SOC, duration_months) - 1 day).
- Sundays and public holidays are excluded from available dates.
- If day groups exceed available dates, AP-only day groups are removed from latest to earliest
  and their hours are redistributed proportionally across remaining AP sessions.
- If AP compression cannot resolve the overrun, it is explicitly reported rather than
  silently pushing sessions past EOC.
"""
from __future__ import annotations

import calendar
import re
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

DAY_NAME_TO_NUM = {
    "mon": 0, "monday": 0,
    "tue": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}

DAY_NUM_TO_NAME = [
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"
]

LEARNING_DESIGN_TYPES = ("EL", "FC", "AS", "PP", "PI", "AP", "SA")


def norm(value: Any) -> str:
    return str(value or "").strip().upper()


def add_months(start_date: date, months: int) -> date:
    """Add calendar months preserving end-of-month clamping."""
    total_months = start_date.month - 1 + months
    year = start_date.year + total_months // 12
    month = total_months % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start_date.day, last_day))


def calculate_eoc(
    soc_date: date,
    duration_months: int | None = None,
    duration_days: int | None = None,
) -> date:
    """Calculate EOC using the exact preserved formula."""
    if duration_days is not None and duration_days > 0:
        return soc_date + timedelta(days=duration_days - 1)
    if duration_months is not None and duration_months > 0:
        return add_months(soc_date, duration_months) - timedelta(days=1)
    raise ValueError("Either duration_days or duration_months must be a positive integer.")


def as_hours(value: Any) -> float | None:
    """Parse duration into hours (supports numeric, '30 mins', '1.5 hrs', etc.)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        text = value.strip().casefold()
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?)?", text)
        if match:
            hours = float(match.group(1))
            unit = match.group(2) or ""
            return hours / 60 if unit.startswith(("minute", "min")) else hours
    return None


def is_synchronous(delivery_mode: Any) -> bool:
    """Exact rule: SYNC present and ASYNC not present."""
    mode = norm(delivery_mode)
    return "SYNC" in mode and "ASYNC" not in mode


def parse_permitted_days(value: list[str] | str | None) -> list[str]:
    """Normalize weekday names or comma-separated tokens to full weekday names."""
    if not value:
        return []
    tokens = value if isinstance(value, list) else value.split(",")
    result: list[str] = []
    for token in tokens:
        cleaned = str(token).strip().lower()
        if not cleaned:
            continue
        key = cleaned[:3]
        if key not in DAY_NAME_TO_NUM:
            raise ValueError(f"Invalid weekday token: {token!r}")
        full_name = DAY_NUM_TO_NAME[DAY_NAME_TO_NUM[key]]
        if full_name not in result:
            result.append(full_name)
    return result


def available_dates_in_window(
    start: date,
    end: date,
    allowed_weekdays: set[int],
    excluded_dates: set[date],
    exclude_sundays: bool = True,
) -> list[date]:
    """Return sorted available dates within [start, end]."""
    dates: list[date] = []
    current = start
    while current <= end:
        weekday = current.weekday()
        if (
            weekday in allowed_weekdays
            and current not in excluded_dates
            and (not exclude_sundays or weekday != 6)
        ):
            dates.append(current)
        current += timedelta(days=1)
    return dates


def compress_ap_day_groups(
    day_groups: dict[int, list[dict[str, Any]]],
    max_days: int,
) -> tuple[dict[int, list[dict[str, Any]]], dict[str, Any]]:
    """Compress AP-only day groups from latest to earliest and redistribute AP hours proportionally.

    Returns (adjusted_day_groups, report).
    """
    ordered_days = sorted(day_groups.keys())
    report: dict[str, Any] = {
        "original_day_groups": len(ordered_days),
        "max_available_days": max_days,
        "removed_days": [],
        "redistributed_ap_hours": 0.0,
        "overrun_days": 0,
    }

    if len(ordered_days) <= max_days:
        return day_groups, report

    working = {d: [dict(s) for s in sessions] for d, sessions in day_groups.items()}
    ap_only_days = [
        d for d in sorted(working.keys(), reverse=True)
        if all(norm(s.get("session_type")) == "AP" for s in working[d])
    ]

    removed_hours = 0.0
    for d in ap_only_days:
        if len(working) <= max_days:
            break
        removed_hours += sum(float(s.get("duration_hours") or 0.0) for s in working[d])
        del working[d]
        report["removed_days"].append(d)

    if removed_hours > 0:
        remaining_ap = [
            s for sessions in working.values() for s in sessions
            if norm(s.get("session_type")) == "AP"
        ]
        total_remaining_ap = sum(float(s.get("duration_hours") or 0.0) for s in remaining_ap)
        if remaining_ap and total_remaining_ap > 0:
            for s in remaining_ap:
                share = float(s.get("duration_hours") or 0.0) / total_remaining_ap
                s["duration_hours"] = round(float(s.get("duration_hours") or 0.0) + removed_hours * share, 2)
        elif remaining_ap:
            equal_share = removed_hours / len(remaining_ap)
            for s in remaining_ap:
                s["duration_hours"] = round(float(s.get("duration_hours") or 0.0) + equal_share, 2)
        report["redistributed_ap_hours"] = round(removed_hours, 2)

    if len(working) > max_days:
        report["overrun_days"] = len(working) - max_days

    return working, report


def learning_design_variance(
    planned: dict[str, float],
    scheduled_sessions: list[dict[str, Any]],
) -> dict[str, dict[str, float]]:
    """Compare planned vs. scheduled hours per activity type (EL, FC, AS, PP, PI, AP, SA)."""
    scheduled: dict[str, float] = defaultdict(float)
    for s in scheduled_sessions:
        stype = norm(s.get("session_type"))
        if stype in LEARNING_DESIGN_TYPES:
            scheduled[stype] += float(s.get("duration_hours") or 0.0)

    summary: dict[str, dict[str, float]] = {}
    for stype in LEARNING_DESIGN_TYPES:
        p = round(float(planned.get(stype, 0.0)), 2)
        a = round(float(scheduled.get(stype, 0.0)), 2)
        summary[stype] = {"planned": p, "scheduled": a, "variance": round(a - p, 2)}
    return summary
