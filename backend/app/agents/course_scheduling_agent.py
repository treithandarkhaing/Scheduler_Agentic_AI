from datetime import timedelta
from app.agents.planning_agent import plan_window
from app.db.models import Holiday, ScheduledSession

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

def _parse_range(value: str | None, field: str):
    if not value:
        raise ValueError(f"{field} is required for the requested schedule days")
    text = value.replace(" ", "")
    try:
        start, end = text.split("-")
        sh, sm = map(int, start.split(":")); eh, em = map(int, end.split(":"))
        if not (0 <= sh < 24 and 0 <= eh < 24 and 0 <= sm < 60 and 0 <= em < 60):
            raise ValueError
        if (eh, em) <= (sh, sm):
            raise ValueError
        return f"{sh:02d}:{sm:02d}", f"{eh:02d}:{em:02d}"
    except Exception as exc:
        raise ValueError(f"Invalid {field} '{value}'. Use HH:MM-HH:MM") from exc

def _overlap(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end

def generate_sessions(db, request):
    start, end = plan_window(
        request.soc_date,
        duration_months=request.duration_months,
        duration_days=getattr(request, "duration_days", None),
    )
    holidays = {h.holiday_date for h in db.query(Holiday).filter(Holiday.holiday_date >= start, Holiday.holiday_date <= end).all()}
    sync_days, async_days = set(request.sync_session_days or []), set(request.async_session_days or [])
    sessions, counter = [], 0
    current = start
    while current <= end:
        day = DAY_ORDER[current.weekday()]
        if current not in holidays:
            modes = []
            if day in sync_days: modes.append("SYNC")
            if day in async_days: modes.append("ASYNC")
            day_sessions = []
            for mode in modes:
                timing = request.weekend_timing if current.weekday() >= 5 else request.weekday_timing
                begin, finish = _parse_range(timing, "weekend_timing" if current.weekday() >= 5 else "weekday_timing")
                if any(_overlap(begin, finish, item[0], item[1]) for item in day_sessions):
                    raise ValueError(f"Time overlap on {current} between sync and async sessions")
                day_sessions.append((begin, finish, mode))
            for begin, finish, mode in day_sessions:
                counter += 1
                sessions.append(ScheduledSession(session_date=current, day_name=day, session_mode=mode,
                    start_time=begin, end_time=finish, session_number=counter))
        current += timedelta(days=1)
    if not sessions:
        raise ValueError("No sessions could be generated. Check permitted days, SOC, duration and holidays.")
    return sessions, start, end, len(holidays)
