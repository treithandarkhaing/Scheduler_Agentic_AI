"""Intake validation agent and execution audit logger."""
from __future__ import annotations

from app.db.models import AgentExecutionLog


def log(db, request_id, agent: str, action: str, outcome: str = "SUCCESS", details: str | None = None):
    """Record an agent step in agent_execution_logs (committed by caller)."""
    db.add(
        AgentExecutionLog(
            request_id=request_id,
            agent_name=agent,
            action=action,
            outcome=outcome,
            details=details,
        )
    )


def validate_intake(payload) -> bool:
    """Validate business-level rules on a SchedulingRequest before planning.

    Handles both month-based (duration_months) and day-based (duration_days) intakes.
    """
    if payload.request_type == "COURSE" and not payload.course_name:
        raise ValueError("Course name is required")
    if payload.request_type == "MODULE" and not payload.module_code:
        raise ValueError("Module code is required")

    dur_months = getattr(payload, "duration_months", None)
    dur_days = getattr(payload, "duration_days", None)
    if dur_months is None and dur_days is None:
        raise ValueError("Either duration_months or duration_days must be provided")
    if dur_months is not None and dur_months < 1:
        raise ValueError("Duration months must be at least 1")
    if dur_days is not None and dur_days < 1:
        raise ValueError("Duration days must be at least 1")
    return True
