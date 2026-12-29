"""Multi-agent scheduling orchestrator coordinating intake, planning, generation, and validation."""
from __future__ import annotations

from app.agents.course_scheduling_agent import generate_sessions
from app.agents.intake_agent import log, validate_intake
from app.agents.module_scheduling_agent import run as run_module
from app.agents.validation_agent import validate_generated_sessions
from app.services.qualification_scheduler import generate_qualification_sessions


def execute(db, request):
    """Run the full scheduling agent pipeline for a SchedulingRequest.

    Returns ``(sessions, metadata_dict)`` where ``metadata_dict`` includes
    ``window_start``, ``window_end``, ``holiday_dates_excluded``, ``session_count``,
    and (for QUALIFICATION requests) compression and Learning Design variance reports.
    """
    validate_intake(request)
    log(db, request.id, "IntakeAgent", "Validate scheduling request")
    log(db, request.id, "PlanningAgent", "Calculate SOC-to-EOC scheduling window")

    extra_meta: dict = {}
    if request.request_type == "QUALIFICATION":
        sessions, start, end, holidays, extra_meta = generate_qualification_sessions(db, request)
        agent = "QualificationSchedulingAgent"
    elif request.request_type == "COURSE":
        sessions, start, end, holidays = generate_sessions(db, request)
        agent = "CourseSchedulingAgent"
    else:
        sessions, start, end, holidays = run_module(db, request)
        agent = "ModuleSchedulingAgent"

    if request.request_type != "QUALIFICATION":
        errors = validate_generated_sessions(sessions)
        if errors:
            log(db, request.id, "ValidationAgent", "Validate generated sessions", "FAILED", "; ".join(errors))
            raise ValueError("Schedule validation failed: " + "; ".join(errors))

    log(
        db,
        request.id,
        agent,
        f"Generate {len(sessions)} sessions",
        details=f"Window {start} to {end}; excluded holidays: {holidays}",
    )
    log(db, request.id, "ValidationAgent", "Validate dates, duplicates and timings")
    return sessions, {
        "window_start": start,
        "window_end": end,
        "holiday_dates_excluded": holidays,
        "session_count": len(sessions),
        **extra_meta,
    }
