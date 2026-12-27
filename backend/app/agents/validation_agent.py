def validate_generated_sessions(sessions):
    errors = []
    seen = set()
    for s in sessions:
        key = (s.session_date, s.session_mode)
        if key in seen:
            errors.append(f"More than one {s.session_mode} session on {s.session_date}")
        seen.add(key)
        if s.start_time >= s.end_time:
            errors.append(f"Invalid time range on {s.session_date}")
    return errors
