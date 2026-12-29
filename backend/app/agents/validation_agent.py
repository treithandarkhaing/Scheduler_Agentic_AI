"""Validation agent for generated non-qualification course/module sessions."""
from __future__ import annotations


def validate_generated_sessions(sessions) -> list[str]:
    """Return a list of duplicate-mode or invalid-time errors found in sessions."""
    errors: list[str] = []
    seen: set[tuple] = set()
    for s in sessions:
        key = (s.session_date, s.session_mode)
        if key in seen:
            errors.append(f"More than one {s.session_mode} session on {s.session_date}")
        seen.add(key)
        if s.start_time >= s.end_time:
            errors.append(f"Invalid time range on {s.session_date}")
    return errors
