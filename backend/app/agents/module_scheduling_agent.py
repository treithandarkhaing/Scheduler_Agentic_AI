"""Module scheduling agent delegating to the deterministic calendar engine."""
from __future__ import annotations

from app.agents.course_scheduling_agent import generate_sessions


def run(db, request):
    """Generate sessions for a single-module request using the calendar engine."""
    return generate_sessions(db, request)
