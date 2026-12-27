from app.db.models import AgentExecutionLog

def log(db, request_id, agent, action, outcome="SUCCESS", details=None):
    db.add(AgentExecutionLog(request_id=request_id, agent_name=agent, action=action, outcome=outcome, details=details))

def validate_intake(payload):
    # Pydantic performs field-level validation; this agent checks business intent.
    if payload.request_type == "COURSE" and not payload.course_name:
        raise ValueError("Course name is required")
    if payload.request_type == "MODULE" and not payload.module_code:
        raise ValueError("Module code is required")
    if payload.duration_months < 1:
        raise ValueError("Duration must be at least one month")
    return True
