from app.agents.course_scheduling_agent import generate_sessions

# The module agent currently uses the same deterministic calendar engine.
# Topic-master sequencing and module Excel template rendering are added when those
# source workbooks are supplied/configured for this deployment.
def run(db, request):
    return generate_sessions(db, request)
