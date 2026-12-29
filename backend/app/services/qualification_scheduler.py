"""Multi-module qualification scheduler preserving all Batch Scheduler formulas."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.agents.course_scheduling_agent import _parse_range
from app.db.models import Holiday, Qualification, ScheduledSession, TopicTemplate
from app.services.scheduling_engine import (
    DAY_NAME_TO_NUM,
    DAY_NUM_TO_NAME,
    available_dates_in_window,
    calculate_eoc,
    compress_ap_day_groups,
    is_synchronous,
    learning_design_variance,
    norm,
)


def _fallback_day_groups_from_module(mod) -> dict[int, list[dict[str, Any]]]:
    """Build session day groups from module Learning Design hours when no TopicTemplate rows exist."""
    activities = [
        ("EL", "ASYNC", float(mod.el_hours)),
        ("FC", "SYNC", float(mod.fc_hours)),
        ("AS", "SYNC", float(mod.as_hours)),
        ("PP", "SYNC", float(mod.pp_hours)),
        ("PI", "ASYNC", float(mod.pi_hours)),
        ("AP", "ASYNC", float(mod.ap_hours)),
        ("SA", "SYNC", float(mod.sa_hours)),
    ]
    groups: dict[int, list[dict[str, Any]]] = {}
    day_num = 1
    for stype, mode, hrs in activities:
        if hrs <= 0:
            continue
        groups.setdefault(day_num, []).append({
            "session_code": f"{mod.module_code}-{stype}01",
            "session_type": stype,
            "delivery_mode": mode,
            "topic_details": f"{mod.module_name} - {stype} ({mode})",
            "duration_hours": hrs,
            "faculty_role": None,
        })
        day_num += 1
    return groups


def generate_qualification_sessions(db, request) -> tuple[list[ScheduledSession], date, date, int, dict[str, Any]]:
    """Generate sequential multi-module sessions for a QUALIFICATION request."""
    start = request.soc_date
    end = calculate_eoc(
        request.soc_date,
        duration_months=request.duration_months,
        duration_days=request.duration_days,
    )

    qual = None
    if request.qualification_id:
        qual = db.get(Qualification, request.qualification_id)
    if qual is None and request.course_name:
        qual = db.scalar(select(Qualification).where(Qualification.code == request.course_name))
    if qual is None:
        raise ValueError("Qualification not found. Provide a valid qualification_id or course_name matching a qualification code.")
    if not qual.modules:
        raise ValueError(f"Qualification '{qual.code}' has no modules configured.")

    countries = [str(c).strip().upper() for c in (getattr(request, "holiday_countries", None) or []) if str(c).strip()]
    hol_q = db.query(Holiday).filter(Holiday.holiday_date >= start, Holiday.holiday_date <= end)
    if countries:
        hol_q = hol_q.filter(Holiday.country_code.in_(countries))
    holidays = {h.holiday_date for h in hol_q.all()}
    sync_wd = {DAY_NAME_TO_NUM[d.lower()[:3]] for d in (request.sync_session_days or [])}
    async_wd = {DAY_NAME_TO_NUM[d.lower()[:3]] for d in (request.async_session_days or [])}
    allowed_wd = sync_wd | async_wd
    if not allowed_wd:
        raise ValueError("At least one permitted sync or async weekday is required.")

    raw_wd = (request.weekday_timing or "").strip()
    if raw_wd in ("", "-", "N/A", "NA"):
        raw_wd = "19:00-22:00"
    raw_we = (request.weekend_timing or "").strip()
    if raw_we in ("", "-", "N/A", "NA"):
        raw_we = "14:00-17:00"
    weekday_begin, weekday_end = _parse_range(raw_wd, "weekday_timing")
    weekend_begin, weekend_end = _parse_range(raw_we, "weekend_timing")

    all_sessions: list[ScheduledSession] = []
    planned_totals: dict[str, float] = defaultdict(float)
    scheduled_dicts: list[dict[str, Any]] = []
    compression_reports: list[dict[str, Any]] = []
    cursor = start
    session_counter = 0

    for mod in qual.modules:
        planned_totals["EL"] += float(mod.el_hours)
        planned_totals["FC"] += float(mod.fc_hours)
        planned_totals["AS"] += float(mod.as_hours)
        planned_totals["PP"] += float(mod.pp_hours)
        planned_totals["PI"] += float(mod.pi_hours)
        planned_totals["AP"] += float(mod.ap_hours)
        planned_totals["SA"] += float(mod.sa_hours)

        topics = db.scalars(
            select(TopicTemplate)
            .where(TopicTemplate.module_code == mod.module_code)
            .order_by(TopicTemplate.session_day, TopicTemplate.session_order)
        ).all()

        if not topics:
            raise ValueError(
                f"Topics Master is required for module '{mod.module_code}'. "
                "Please import topics_master_template.csv under Import -> 3. Topics Master before generating the schedule."
            )
        day_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for t in topics:
            day_groups[t.session_day].append({
                "session_code": t.session_code,
                "session_type": norm(t.session_type),
                "delivery_mode": str(t.delivery_mode or "").strip(),
                "topic_details": t.topic_details,
                "duration_hours": float(t.duration_hours),
                "faculty_role": t.faculty_role,
            })

        all_avail = available_dates_in_window(cursor, end, allowed_wd, holidays, exclude_sundays=True)
        if not all_avail:
            raise ValueError(f"No available dates for module '{mod.module_code}' between {cursor} and {end}.")
        avail_dates = all_avail[:mod.duration_days] if (mod.duration_days and mod.duration_days > 0) else all_avail

        adjusted_groups, comp_report = compress_ap_day_groups(day_groups, len(avail_dates))
        compression_reports.append({"module_code": mod.module_code, **comp_report})

        ordered_group_keys = sorted(adjusted_groups.keys())
        first_gkey = ordered_group_keys[0]
        span_needed = ordered_group_keys[-1] - first_gkey + 1
        use_day_offsets = span_needed <= len(avail_dates) and not comp_report.get("compressed")
        last_used = avail_dates[0]
        for idx, gkey in enumerate(ordered_group_keys):
            slot_idx = (gkey - first_gkey) if use_day_offsets else idx
            if slot_idx >= len(avail_dates):
                break
            s_date = avail_dates[slot_idx]
            last_used = s_date
            day_name = DAY_NUM_TO_NAME[s_date.weekday()]
            begin, finish = (weekend_begin, weekend_end) if s_date.weekday() >= 5 else (weekday_begin, weekday_end)

            for entry in adjusted_groups[gkey]:
                session_counter += 1
                raw_mode = str(entry.get("delivery_mode") or "").strip()
                mode_label = raw_mode[:40] if raw_mode else ("SYNC" if is_synchronous(raw_mode) else "ASYNC")
                hrs = float(entry["duration_hours"])
                all_sessions.append(
                    ScheduledSession(
                        module_code=mod.module_code,
                        module_name=mod.module_name,
                        session_code=entry.get("session_code"),
                        session_type=entry.get("session_type"),
                        session_details=entry.get("topic_details"),
                        duration_hours=Decimal(str(round(hrs, 2))),
                        faculty_name=entry.get("faculty_role"),
                        session_date=s_date,
                        day_name=day_name,
                        session_mode=mode_label,
                        start_time=begin,
                        end_time=finish,
                        session_number=session_counter,
                    )
                )
                scheduled_dicts.append({
                    "session_type": entry.get("session_type"),
                    "duration_hours": hrs,
                })

        cursor = last_used + timedelta(days=1)

    if not all_sessions:
        raise ValueError("No qualification sessions could be generated.")

    variance = learning_design_variance(planned_totals, scheduled_dicts)
    meta = {"compression_reports": compression_reports, "learning_design_variance": variance}
    return all_sessions, start, end, len(holidays), meta
