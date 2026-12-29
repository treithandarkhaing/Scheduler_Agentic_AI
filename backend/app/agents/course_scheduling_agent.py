"""Deterministic calendar-based course scheduling agent."""
from __future__ import annotations

from datetime import timedelta

from app.agents.planning_agent import plan_window
from app.db.models import Holiday, ScheduledSession

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _parse_range(value: str | None, field: str) -> tuple[str, str]:
    """Parse an 'HH:MM-HH:MM' timing string into normalized (start, end) strings."""
    if not value:
        raise ValueError(f"{field} is required for the requested schedule days")
    text = value.replace(" ", "")
    try:
        start, end = text.split("-")
        sh, sm = map(int, start.split(":"))
        eh, em = map(int, end.split(":"))
        if not (0 <= sh < 24 and 0 <= eh < 24 and 0 <= sm < 60 and 0 <= em < 60):
            raise ValueError
        if (eh, em) <= (sh, sm):
            raise ValueError
        return f"{sh:02d}:{sm:02d}", f"{eh:02d}:{em:02d}"
    except Exception as exc:
        raise ValueError(f"Invalid {field} '{value}'. Use HH:MM-HH:MM") from exc


def _overlap(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    """Return True when two [start, end) HH:MM time intervals overlap."""
    return a_start < b_end and b_start < a_end


def generate_sessions(db, request):
    """Generate non-qualification calendar sessions between SOC and EOC."""
    start, end = plan_window(
        request.soc_date,
        duration_months=request.duration_months,
        duration_days=getattr(request, "duration_days", None),
    )
    countries = [
        str(c).strip().upper()
        for c in (getattr(request, "holiday_countries", None) or [])
        if str(c).strip()
    ]
    hol_q = db.query(Holiday).filter(Holiday.holiday_date >= start, Holiday.holiday_date <= end)
    if countries:
        hol_q = hol_q.filter(Holiday.country_code.in_(countries))
    holidays = {h.holiday_date for h in hol_q.all()}

    sync_days = set(request.sync_session_days or [])
    async_days = set(request.async_session_days or [])
    sessions: list[ScheduledSession] = []
    counter = 0
    current = start

    while current <= end:
        day = DAY_ORDER[current.weekday()]
        if current not in holidays:
            modes: list[str] = []
            if day in sync_days:
                modes.append("SYNC")
            if day in async_days:
                modes.append("ASYNC")

            day_sessions: list[tuple[str, str, str]] = []
            is_weekend = current.weekday() >= 5
            for mode in modes:
                field = "weekend_timing" if is_weekend else "weekday_timing"
                timing = request.weekend_timing if is_weekend else request.weekday_timing
                begin, finish = _parse_range(timing, field)
                if any(_overlap(begin, finish, item[0], item[1]) for item in day_sessions):
                    raise ValueError(f"Time overlap on {current} between sync and async sessions")
                day_sessions.append((begin, finish, mode))

            for begin, finish, mode in day_sessions:
                counter += 1
                sessions.append(
                    ScheduledSession(
                        session_date=current,
                        day_name=day,
                        session_mode=mode,
                        start_time=begin,
                        end_time=finish,
                        session_number=counter,
                    )
                )
        current += timedelta(days=1)

    if not sessions:
        raise ValueError("No sessions could be generated. Check permitted days, SOC, duration and holidays.")
    return sessions, start, end, len(holidays)
