"""FastAPI REST API routes for Scheduler Agentic AI (/api/v1)."""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import uuid
import zipfile
from datetime import date, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.orchestrator import execute
from app.core.config import settings
from app.core.security import (
    VALID_ROLES,
    create_access_token,
    ensure_default_users,
    get_current_user,
    hash_password,
    require_admin,
    require_any,
    require_pm,
    verify_password,
)
from app.db.database import SessionLocal, get_db
from app.db.models import (
    AgentExecutionLog,
    FacultyMember,
    Holiday,
    Qualification,
    QualificationModule,
    ScheduleOutput,
    ScheduledSession,
    SchedulingRequest,
    TopicTemplate,
    User,
)
from app.schemas.request import QualificationCreate, SchedulingRequestCreate
from app.services.export_service import (
    export_by_format,
    export_compliance_cover_excel,
    export_compliance_cover_pdf,
    export_request,
)
from app.services.groq_mapping_service import analyze_import_columns, fetch_holidays_with_groq
from app.services.import_service import (
    apply_column_mapping,
    detect_import_duplicates,
    list_excel_sheets,
    parse_faculty_rows,
    parse_holiday_rows,
    parse_module_request_rows,
    parse_modules_rows,
    parse_topics_rows,
    read_tabular_upload,
)
from app.services.scheduling_engine import is_synchronous
from app.services.template_service import TEMPLATES, build_template_csv

router = APIRouter(prefix="/api/v1", tags=["Scheduler"])


# ---------------------------------------------------------------------------
# Authentication & Session Endpoints
# ---------------------------------------------------------------------------
@router.post("/auth/login")
async def login(request: Request, db: Session = Depends(get_db)):
    ensure_default_users(db)
    data = await request.json()
    username = str(data.get("username") or "").strip().lower()
    password = str(data.get("password") or "")
    if not username or not password:
        raise HTTPException(400, "Username and password are required.")
    user = db.scalar(select(User).where(func.lower(User.username) == username))
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(401, "Invalid username or password.")
    if not user.active:
        raise HTTPException(403, "Your account is deactivated. Contact your Administrator.")
    token = create_access_token(user)
    return {
        "token": token,
        "token_type": "bearer",
        "id": str(user.id),
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name,
        "email": user.email or "",
    }


@router.get("/auth/me")
def get_me(user: User = Depends(get_current_user)):
    return {
        "id": str(user.id),
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name,
        "email": user.email or "",
        "active": bool(user.active),
    }

def _run_request(request_id):
    db = SessionLocal()
    try:
        item = db.get(SchedulingRequest, request_id)
        if not item: return
        db.query(ScheduledSession).filter(ScheduledSession.request_id == request_id).delete()
        try:
            sessions, summary = execute(db, item)
            for s in sessions: s.request_id = item.id; db.add(s)
            item.eoc_date = summary.get("window_end")
            item.status = "SCHEDULED"
            db.commit()
            db.refresh(item)
            export_request(item, sessions)
        except Exception as exc:
            db.rollback()
            item = db.get(SchedulingRequest, request_id)
            if item:
                item.status = "REVIEW_REQUIRED"
                db.add(AgentExecutionLog(request_id=request_id, agent_name="Orchestrator", action="Schedule generation", outcome="FAILED", details=str(exc)))
                db.commit()
    finally:
        db.close()

def _dispatch_request(background: BackgroundTasks, request_id):
    import os
    if os.getenv("VERCEL"):
        _run_request(request_id)
    else:
        background.add_task(_run_request, request_id)


@router.post("/requests", status_code=202)
def create_request(payload: SchedulingRequestCreate, background: BackgroundTasks, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    item = SchedulingRequest(**payload.model_dump())
    db.add(item); db.commit(); db.refresh(item)
    _dispatch_request(background, item.id)
    db.refresh(item)
    return {"id": str(item.id), "status": item.status, "message": "Request accepted; orchestration started."}

@router.get("/requests")
def list_requests(db: Session = Depends(get_db), _: User = Depends(require_any)):
    rows = db.scalars(select(SchedulingRequest).order_by(SchedulingRequest.created_at.desc())).all()
    return [{"id": str(r.id), "request_type": r.request_type, "course_name": r.course_name, "module_code": r.module_code,
             "mode": r.mode, "soc_date": r.soc_date, "eoc_date": r.eoc_date,
             "duration_months": r.duration_months, "duration_days": r.duration_days,
             "holiday_countries": r.holiday_countries or [], "status": r.status,
             "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@router.get("/analytics/pm")
def get_pm_analytics(
    year: int | None = None,
    include_archived: bool = False,
    date_by: str = "created",
    db: Session = Depends(get_db),
    _: User = Depends(require_pm),
):
    from collections import Counter, defaultdict
    all_rows = db.scalars(select(SchedulingRequest)).all()
    archived_count = sum(1 for r in all_rows if r.status == "ARCHIVED")
    source_rows = all_rows if include_archived else [r for r in all_rows if r.status != "ARCHIVED"]

    def _ref_date(r: SchedulingRequest):
        if date_by == "soc":
            return r.soc_date
        if r.created_at is not None:
            return r.created_at.date()
        return r.soc_date

    year_counter: Counter[int] = Counter()
    for r in source_rows:
        d = _ref_date(r)
        if d:
            year_counter[d.year] += 1

    filtered = [
        r for r in source_rows
        if (year is None) or (_ref_date(r) is not None and _ref_date(r).year == year)
    ]

    month_counter: Counter[str] = Counter()
    intake_months: set[str] = set()
    qual_map: dict[str, dict] = defaultdict(lambda: {"intakes": 0, "scheduled": 0, "intake_dates": []})
    for r in filtered:
        d = _ref_date(r)
        if d:
            month_counter[f"{d.year}-{d.month:02d}"] += 1
        if r.soc_date:
            intake_months.add(f"{r.soc_date.year}-{r.soc_date.month:02d}")
        qkey = r.course_name or r.module_code or "Unassigned"
        entry = qual_map[qkey]
        entry["intakes"] += 1
        if r.status == "SCHEDULED":
            entry["scheduled"] += 1
        if r.soc_date:
            entry["intake_dates"].append(r.soc_date.isoformat())

    total = len(filtered)
    by_qualification = sorted(
        [
            {
                "code": code,
                "intakes": v["intakes"],
                "scheduled": v["scheduled"],
                "share_pct": round((v["intakes"] / total) * 100, 1) if total else 0.0,
                "intake_dates": sorted(set(v["intake_dates"])),
            }
            for code, v in qual_map.items()
        ],
        key=lambda x: (-x["intakes"], x["code"]),
    )
    by_month = [
        {
            "month": ym,
            "label": datetime.strptime(ym, "%Y-%m").strftime("%b %Y"),
            "count": month_counter[ym],
        }
        for ym in sorted(month_counter.keys())
    ]

    return {
        "date_by": "soc" if date_by == "soc" else "created",
        "year_filter": year,
        "total_intakes": total,
        "scheduled_count": sum(1 for r in filtered if r.status == "SCHEDULED"),
        "review_count": sum(1 for r in filtered if r.status in ("REVIEW_REQUIRED", "FAILED")),
        "archived_count": archived_count,
        "unique_intake_months": len(intake_months),
        "by_year": [{"year": y, "count": year_counter[y]} for y in sorted(year_counter.keys())],
        "by_month": by_month,
        "by_qualification": by_qualification,
        "top_qualification": by_qualification[0] if by_qualification else None,
    }

def _build_learning_design(db: Session, r: SchedulingRequest) -> list[dict]:
    qual = None
    if r.qualification_id:
        qual = db.get(Qualification, r.qualification_id)
    if qual is None and r.request_type == "QUALIFICATION" and r.course_name:
        qual = db.scalar(select(Qualification).where(Qualification.code == r.course_name))
    if not qual or not qual.modules:
        return []
    return [
        {
            "id": str(m.id),
            "module_order": m.module_order,
            "module_code": m.module_code,
            "module_name": m.module_name,
            "duration_days": m.duration_days,
            "EL": float(m.el_hours),
            "FC": float(m.fc_hours),
            "AS": float(m.as_hours),
            "PP": float(m.pp_hours),
            "PI": float(m.pi_hours),
            "AP": float(m.ap_hours),
            "SA": float(m.sa_hours),
            "total": float(m.total_hours),
        }
        for m in sorted(qual.modules, key=lambda x: x.module_order)
    ]


def _time_to_minutes(t: str | None) -> int | None:
    if not t:
        return None
    parts = str(t).strip().split(":")
    if len(parts) != 2:
        return None
    try:
        return int(parts[0]) * 60 + int(parts[1])
    except ValueError:
        return None


def _detect_faculty_clashes(db: Session, candidate_rows: list[dict]) -> list[dict]:
    """Detect overlapping SYNC sessions assigned to the same faculty across active cohorts."""
    skip_names = {"", "TBA", "NA", "N/A", "-"}
    valid = []
    for row in candidate_rows:
        if not is_synchronous(row.get("session_mode")):
            continue
        fname = str(row.get("faculty_name") or "").strip()
        if fname.upper() in skip_names:
            continue
        valid.append({**row, "faculty_name": fname})
    if not valid:
        return []

    dates = {r["session_date"] for r in valid}
    names_lower = {r["faculty_name"].lower() for r in valid}
    cand_ids = {r["session_id"] for r in valid if r.get("session_id")}

    existing_rows = db.execute(
        select(ScheduledSession, SchedulingRequest)
        .join(SchedulingRequest, ScheduledSession.request_id == SchedulingRequest.id)
        .where(
            SchedulingRequest.status != "ARCHIVED",
            ScheduledSession.session_date.in_(dates),
            func.lower(func.trim(ScheduledSession.faculty_name)).in_(names_lower),
        )
    ).all()

    clashes = []
    for c in valid:
        c_s = _time_to_minutes(c.get("start_time"))
        c_e = _time_to_minutes(c.get("end_time"))
        if c_s is None or c_e is None:
            continue
        c_name_l = c["faculty_name"].lower()
        for ex_s, ex_r in existing_rows:
            if ex_s.id in cand_ids:
                continue
            if not is_synchronous(ex_s.session_mode):
                continue
            if ex_s.session_date != c["session_date"]:
                continue
            if str(ex_s.faculty_name or "").strip().lower() != c_name_l:
                continue
            e_s = _time_to_minutes(ex_s.start_time)
            e_e = _time_to_minutes(ex_s.end_time)
            if e_s is None or e_e is None:
                continue
            if c_s < e_e and e_s < c_e:
                cohort_code = ex_r.course_name or ex_r.module_code or "Cohort"
                if ex_r.soc_date:
                    cohort_code = f"{cohort_code}-{ex_r.soc_date:%m%y}"
                clashes.append({
                    "session_id": str(c["session_id"]) if c.get("session_id") else None,
                    "faculty_name": c["faculty_name"],
                    "date": c["session_date"].isoformat(),
                    "time": f"{c.get('start_time')}-{c.get('end_time')}",
                    "module_code": c.get("module_code") or "",
                    "conflict_request_id": str(ex_r.id),
                    "conflict_cohort": cohort_code,
                    "conflict_module": ex_s.module_code or "",
                    "conflict_time": f"{ex_s.start_time}-{ex_s.end_time}",
                })
    return clashes


@router.get("/requests/{request_id}")
def get_request(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    r = db.get(SchedulingRequest, request_id)
    if not r: raise HTTPException(404, "Request not found")
    learning_design = _build_learning_design(db, r)
    return {"id": str(r.id), "request_type": r.request_type, "course_name": r.course_name, "module_code": r.module_code,
            "mode": r.mode, "soc_date": r.soc_date, "eoc_date": r.eoc_date,
            "duration_months": r.duration_months, "duration_days": r.duration_days, "status": r.status,
            "schedule_type": r.schedule_type,
            "sync_session_days": r.sync_session_days or [],
            "async_session_days": r.async_session_days or [],
            "holiday_countries": r.holiday_countries or [],
            "weekday_timing": r.weekday_timing or "",
            "weekend_timing": r.weekend_timing or "",
            "learning_design": learning_design,
            "sessions": [{"id": str(s.id), "session_number": s.session_number, "date": s.session_date, "day": s.day_name,
                          "mode": s.session_mode, "start_time": s.start_time, "end_time": s.end_time,
                          "module_code": s.module_code, "module_name": s.module_name,
                          "session_code": s.session_code, "session_type": s.session_type,
                          "session_details": s.session_details, "faculty_name": s.faculty_name,
                          "duration_hours": float(s.duration_hours) if s.duration_hours is not None else None}
                         for s in sorted(r.sessions, key=lambda x: (x.session_date, x.session_number))]}


@router.patch("/requests/{request_id}")
async def update_request(request_id: uuid.UUID, request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    from datetime import date as _date
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    data = await request.json()
    for field in ("mode", "schedule_type", "weekday_timing", "weekend_timing", "course_name", "module_code"):
        if field in data:
            setattr(r, field, data[field])
    if "soc_date" in data and data["soc_date"]:
        r.soc_date = _date.fromisoformat(str(data["soc_date"]))
    if "duration_months" in data:
        r.duration_months = int(data["duration_months"]) if data["duration_months"] not in (None, "") else None
    if "duration_days" in data:
        r.duration_days = int(data["duration_days"]) if data["duration_days"] not in (None, "") else None
    if "sync_session_days" in data and isinstance(data["sync_session_days"], list):
        r.sync_session_days = data["sync_session_days"]
    if "async_session_days" in data and isinstance(data["async_session_days"], list):
        r.async_session_days = data["async_session_days"]
    if "holiday_countries" in data and isinstance(data["holiday_countries"], list):
        r.holiday_countries = [str(c).strip().upper() for c in data["holiday_countries"] if str(c).strip()]
    db.commit()
    db.refresh(r)
    return {"id": str(r.id), "updated": True}


@router.patch("/sessions/{session_id}")
async def update_session(session_id: uuid.UUID, request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    sess = db.get(ScheduledSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    data = await request.json()
    for field in ("session_details", "faculty_name", "start_time", "end_time", "session_mode", "session_type"):
        if field in data:
            setattr(sess, field, data[field])
    if "duration_hours" in data and data["duration_hours"] not in (None, ""):
        from decimal import Decimal
        sess.duration_hours = Decimal(str(data["duration_hours"]))
    db.commit()
    db.refresh(sess)
    clashes = _detect_faculty_clashes(db, [{
        "session_id": sess.id,
        "request_id": sess.request_id,
        "module_code": sess.module_code,
        "session_date": sess.session_date,
        "session_mode": sess.session_mode,
        "start_time": sess.start_time,
        "end_time": sess.end_time,
        "faculty_name": sess.faculty_name,
    }])
    return {"id": str(sess.id), "updated": True, "clashes": clashes}


# --- Faculty Directory, Bulk Assign & Clash Detection ---

@router.get("/faculty")
def list_faculty(db: Session = Depends(get_db), _: User = Depends(require_any)):
    rows = db.scalars(select(FacultyMember).order_by(FacultyMember.name)).all()
    return [
        {
            "id": str(f.id),
            "name": f.name,
            "role": f.role,
            "email": f.email or "",
            "active": bool(f.active),
        }
        for f in rows
    ]


@router.post("/faculty", status_code=201)
async def create_faculty(request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    data = await request.json()
    name = str(data.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Faculty name is required.")
    dup = db.scalar(select(FacultyMember).where(func.lower(FacultyMember.name) == name.lower()))
    if dup:
        raise HTTPException(409, f"Faculty '{name}' already exists.")
    member = FacultyMember(
        name=name,
        role=str(data.get("role") or "Lecturer").strip() or "Lecturer",
        email=str(data.get("email") or "").strip() or None,
        active=bool(data.get("active", True)),
    )
    db.add(member)
    db.commit()
    db.refresh(member)
    return {"id": str(member.id), "name": member.name, "role": member.role, "email": member.email or "", "active": member.active}


@router.patch("/faculty/{faculty_id}")
async def update_faculty(faculty_id: uuid.UUID, request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    member = db.get(FacultyMember, faculty_id)
    if not member:
        raise HTTPException(404, "Faculty member not found.")
    data = await request.json()
    if "name" in data:
        new_name = str(data.get("name") or "").strip()
        if not new_name:
            raise HTTPException(400, "Faculty name cannot be empty.")
        dup = db.scalar(
            select(FacultyMember).where(
                FacultyMember.id != faculty_id,
                func.lower(FacultyMember.name) == new_name.lower(),
            )
        )
        if dup:
            raise HTTPException(409, f"Faculty '{new_name}' already exists.")
        member.name = new_name
    if "role" in data:
        member.role = str(data.get("role") or "Lecturer").strip() or "Lecturer"
    if "email" in data:
        member.email = str(data.get("email") or "").strip() or None
    if "active" in data:
        member.active = bool(data["active"])
    db.commit()
    db.refresh(member)
    return {"id": str(member.id), "updated": True}


@router.delete("/faculty/{faculty_id}")
def delete_faculty(faculty_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    member = db.get(FacultyMember, faculty_id)
    if not member:
        raise HTTPException(404, "Faculty member not found.")
    db.delete(member)
    db.commit()
    return {"id": str(faculty_id), "deleted": True}


@router.post("/faculty/import")
async def import_faculty(
    file: UploadFile = File(...),
    import_mode: str = Form("upsert"),
    db: Session = Depends(get_db),
    _: User = Depends(require_pm),
):
    if not file.filename.lower().endswith((".csv", ".xlsx")):
        raise HTTPException(400, "Upload a .csv or .xlsx file")
    raw_bytes = await file.read()
    mode = (import_mode or "upsert").strip().lower()
    try:
        headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet="Faculty")
        items = parse_faculty_rows(headers, rows)
        imported = updated = skipped = 0
        if mode == "replace":
            db.query(FacultyMember).delete()
            db.flush()
        for rec in items:
            existing = db.scalar(
                select(FacultyMember).where(func.lower(FacultyMember.name) == rec["name"].lower())
            )
            if existing:
                if mode == "skip_duplicates":
                    skipped += 1
                    continue
                existing.role = rec["role"]
                existing.email = rec["email"]
                existing.active = rec["active"]
                updated += 1
            else:
                db.add(FacultyMember(**rec))
                db.flush()
                imported += 1
        db.commit()
        return {"imported": imported, "updated": updated, "skipped": skipped, "total": imported + updated}
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


@router.post("/requests/{request_id}/assign-faculty")
async def bulk_assign_faculty(request_id: uuid.UUID, request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    data = await request.json()
    module_code = str(data.get("module_code") or "").strip()
    faculty_name = str(data.get("faculty_name") or "").strip()
    lecturer = str(data.get("lecturer_name") or "").strip()
    mentor = str(data.get("mentor_name") or "").strip()
    apply_to = str(data.get("apply_to") or data.get("scope") or "all_sync").strip().lower()
    raw_ids = data.get("session_ids") or []
    selected_ids = {str(x).strip() for x in raw_ids if str(x).strip()}
    force = bool(data.get("force", False))

    stmt = select(ScheduledSession).where(ScheduledSession.request_id == request_id)
    if module_code:
        stmt = stmt.where(ScheduledSession.module_code == module_code)
    sessions = db.scalars(stmt).all()
    if not sessions:
        raise HTTPException(404, "No sessions found for the specified module.")

    planned: list[tuple[ScheduledSession, str]] = []
    candidates: list[dict] = []

    if apply_to in ("all_sync", "selected"):
        target_name = faculty_name or lecturer or mentor
        if not target_name:
            raise HTTPException(400, "Please select or enter a faculty name to assign.")
        if apply_to == "selected" and not selected_ids:
            raise HTTPException(400, "Please select at least one session checkbox to assign.")
        for s in sessions:
            if apply_to == "all_sync" and not is_synchronous(s.session_mode):
                continue
            if apply_to == "selected" and str(s.id) not in selected_ids:
                continue
            planned.append((s, target_name))
            candidates.append({
                "session_id": s.id,
                "request_id": s.request_id,
                "module_code": s.module_code,
                "session_date": s.session_date,
                "session_mode": s.session_mode,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "faculty_name": target_name,
            })
    else:
        if not lecturer and not mentor:
            raise HTTPException(400, "Please select at least a Lecturer or Mentor to assign.")
        mentor_types = {"AS", "PM", "PP", "PI", "AP"}
        for s in sessions:
            stype = str(s.session_type or "").upper()
            target_name = None
            if apply_to == "all":
                target_name = lecturer or mentor
            elif apply_to == "sync":
                if is_synchronous(s.session_mode):
                    target_name = mentor if (stype in mentor_types and mentor) else (lecturer or mentor)
            else:  # smart by type
                target_name = (mentor or None) if stype in mentor_types else (lecturer or None)
            if target_name:
                planned.append((s, target_name))
                candidates.append({
                    "session_id": s.id,
                    "request_id": s.request_id,
                    "module_code": s.module_code,
                    "session_date": s.session_date,
                    "session_mode": s.session_mode,
                    "start_time": s.start_time,
                    "end_time": s.end_time,
                    "faculty_name": target_name,
                })

    if not planned:
        return {"assigned": 0, "clash_detected": False, "clashes": []}

    clashes = _detect_faculty_clashes(db, candidates)
    if clashes and not force:
        return {"assigned": 0, "clash_detected": True, "clashes": clashes}

    for s, target_name in planned:
        s.faculty_name = target_name
    db.commit()
    return {"assigned": len(planned), "clash_detected": bool(clashes), "clashes": clashes}


@router.get("/requests/{request_id}/faculty-clashes")
def get_request_faculty_clashes(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    candidates = [
        {
            "session_id": s.id,
            "request_id": s.request_id,
            "module_code": s.module_code,
            "session_date": s.session_date,
            "session_mode": s.session_mode,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "faculty_name": s.faculty_name,
        }
        for s in r.sessions
    ]
    clashes = _detect_faculty_clashes(db, candidates)
    return {"count": len(clashes), "clashes": clashes}


@router.get("/stats")
def get_stats(db: Session = Depends(get_db), _: User = Depends(require_any)):
    from sqlalchemy import func
    country_rows = db.execute(
        select(Holiday.country_code, func.count()).group_by(Holiday.country_code)
    ).all()
    holiday_countries = {(c or "SG"): int(cnt) for c, cnt in country_rows}
    return {
        "holidays": db.scalar(select(func.count()).select_from(Holiday)) or 0,
        "holiday_countries": holiday_countries,
        "qualifications": db.scalar(select(func.count()).select_from(Qualification)) or 0,
        "modules": db.scalar(select(func.count()).select_from(QualificationModule)) or 0,
        "topics": db.scalar(select(func.count()).select_from(TopicTemplate)) or 0,
        "requests": db.scalar(select(func.count()).select_from(SchedulingRequest)) or 0,
    }

@router.post("/requests/{request_id}/run", status_code=202)
def rerun_request(request_id: uuid.UUID, background: BackgroundTasks, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    if not db.get(SchedulingRequest, request_id): raise HTTPException(404, "Request not found")
    _dispatch_request(background, request_id)
    return {"id": str(request_id), "message": "Scheduling rerun accepted."}


@router.post("/requests/{request_id}/archive")
def archive_request(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.status != "SCHEDULED":
        raise HTTPException(400, "Only SCHEDULED requests can be archived. Drafts can be deleted.")
    r.status = "ARCHIVED"
    db.commit()
    return {"id": str(r.id), "status": r.status}


@router.post("/requests/{request_id}/restore")
def restore_request(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.status != "ARCHIVED":
        raise HTTPException(400, "Only ARCHIVED requests can be restored.")
    r.status = "SCHEDULED"
    db.commit()
    return {"id": str(r.id), "status": r.status}


@router.delete("/requests/{request_id}")
def delete_request(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.status == "SCHEDULED":
        raise HTTPException(400, "SCHEDULED requests cannot be deleted permanently. Archive them instead.")
    db.query(AgentExecutionLog).filter(AgentExecutionLog.request_id == request_id).delete()
    db.delete(r)
    db.commit()
    return {"id": str(request_id), "deleted": True}

@router.get("/requests/{request_id}/export")
def download_export(
    request_id: uuid.UUID,
    format: str = "excel",
    module_code: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_any),
):
    r = db.get(SchedulingRequest, request_id)
    if not r: raise HTTPException(404, "Request not found")
    sessions = r.sessions
    if module_code:
        sessions = [s for s in sessions if (s.module_code or "").upper() == module_code.upper()]
        if not sessions:
            raise HTTPException(404, f"No sessions found for module '{module_code}'")
    try:
        path = export_by_format(r, sessions, format, module_code=module_code)
    except RuntimeError as exc:
        raise HTTPException(501, str(exc))
    except Exception as exc:
        raise HTTPException(400, str(exc))
    fmt_key = "SMS_IMPORT" if format.lower() in ("sms", "sms_import") else ("PDF" if format.lower() == "pdf" else "EXCEL")
    db.add(ScheduleOutput(request_id=r.id, output_format=fmt_key, file_path=str(path), file_name=path.name))
    db.commit()
    return FileResponse(path, filename=path.name)


@router.get("/requests/{request_id}/export-all-modules")
def download_all_modules_zip(
    request_id: uuid.UUID,
    format: str = "all",
    db: Session = Depends(get_db),
    _: User = Depends(require_any),
):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if not r.sessions:
        raise HTTPException(404, "No scheduled sessions found for this request")

    fmt_req = (format or "all").strip().lower()
    is_compliance = fmt_req == "compliance"
    if fmt_req in ("all", "compliance"):
        formats = ["excel", "pdf", "sms"]
    elif fmt_req in ("excel", "xlsx"):
        formats = ["excel"]
    elif fmt_req == "pdf":
        formats = ["pdf"]
    elif fmt_req in ("sms", "sms_import"):
        formats = ["sms"]
    else:
        raise HTTPException(400, f"Unsupported format '{format}'. Use 'excel', 'pdf', 'sms', 'all', or 'compliance'.")

    # Group sessions by module preserving chronological first-appearance order
    ordered = sorted(r.sessions, key=lambda x: (x.session_date, x.session_number))
    mod_groups: dict[str, list] = {}
    for s in ordered:
        key = getattr(s, "module_code", None) or r.module_code or r.course_name or "GENERAL"
        mod_groups.setdefault(key, []).append(s)

    course_safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in (r.course_name or r.module_code or "schedule"))
    buf = io.BytesIO()
    try:
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if is_compliance:
                ld_rows = _build_learning_design(db, r)
                cover_xlsx = export_compliance_cover_excel(r, ordered, ld_rows)
                cover_pdf = export_compliance_cover_pdf(r, ordered, ld_rows)
                zf.write(cover_xlsx, arcname=f"00_Compliance_Cover_{course_safe}.xlsx")
                zf.write(cover_pdf, arcname=f"00_Compliance_Cover_{course_safe}.pdf")
            for idx, (mc, mod_sessions) in enumerate(mod_groups.items(), start=1):
                safe_mc = "".join(c if c.isalnum() or c in "-_" else "_" for c in mc)
                for fmt in formats:
                    out_path = export_by_format(r, mod_sessions, fmt, module_code=mc)
                    if fmt == "sms":
                        arcname = f"M{idx}_{safe_mc}_SMS_Import.xlsx"
                    elif fmt == "pdf":
                        arcname = f"M{idx}_{safe_mc}.pdf"
                    else:
                        arcname = f"M{idx}_{safe_mc}.xlsx"
                    if len(formats) > 1:
                        folder = "SMS_Import" if fmt == "sms" else ("PDF" if fmt == "pdf" else "Excel")
                        arcname = f"{folder}/{arcname}"
                    zf.write(out_path, arcname=arcname)
    except RuntimeError as exc:
        raise HTTPException(501, str(exc))
    except Exception as exc:
        raise HTTPException(400, str(exc))

    buf.seek(0)
    suffix = "Compliance_Bundle" if is_compliance else f"Modules_{fmt_req.upper()}"
    zip_name = f"{course_safe}_{r.soc_date:%Y%m%d}_{suffix}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )


@router.get("/requests/{request_id}/outputs")
def list_outputs(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    rows = db.scalars(
        select(ScheduleOutput)
        .where(ScheduleOutput.request_id == request_id)
        .order_by(ScheduleOutput.created_at.desc())
    ).all()
    return [
        {"id": str(o.id), "format": o.output_format, "file_name": o.file_name, "created_at": o.created_at}
        for o in rows
    ]

@router.get("/requests/{request_id}/logs")
def get_logs(request_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    rows = db.scalars(select(AgentExecutionLog).where(AgentExecutionLog.request_id == request_id).order_by(AgentExecutionLog.created_at)).all()
    return [{"agent": x.agent_name, "action": x.action, "outcome": x.outcome, "details": x.details, "created_at": x.created_at} for x in rows]

@router.post("/requests/import-course-csv", status_code=202)
async def import_course_csv(request: Request, background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db), _: User = Depends(require_pm)):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Upload a .csv file")
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    required = {"course_name", "soc_date", "duration_in_months", "sync_session_days", "async_session_days", "weekday_timing", "weekend_timing"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise HTTPException(400, f"CSV must include columns: {', '.join(sorted(required))}")
    day_map = {"mon":"Monday", "tue":"Tuesday", "wed":"Wednesday", "thu":"Thursday", "fri":"Friday", "sat":"Saturday", "sun":"Sunday"}
    created = []
    try:
        for row in reader:
            soc = None
            for fmt in ("%Y-%m-%d", "%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y"):
                try: soc = datetime.strptime(row["soc_date"].strip(), fmt).date(); break
                except ValueError: pass
            if soc is None: raise ValueError(f"Invalid SOC date for {row.get('course_name')}: {row.get('soc_date')}")
            def parse_days(value):
                result = []
                for token in (value or "").split(","):
                    token = token.strip()
                    if token:
                        key = token[:3].lower()
                        if key not in day_map: raise ValueError(f"Invalid weekday token: {token}")
                        if day_map[key] not in result: result.append(day_map[key])
                return result
            item = SchedulingRequest(request_type="COURSE", course_name=row["course_name"].strip(),
                soc_date=soc, duration_months=int(row["duration_in_months"]), schedule_type=row.get("schedule_type") or "CUSTOM",
                sync_session_days=parse_days(row.get("sync_session_days")), async_session_days=parse_days(row.get("async_session_days")),
                weekday_timing=(row.get("weekday_timing") or "").replace(" ", ""),
                weekend_timing=(row.get("weekend_timing") or "").replace(" ", ""), source_system="CSV_IMPORT")
            if not item.sync_session_days and not item.async_session_days: raise ValueError(f"No permitted days for {item.course_name}")
            db.add(item); created.append(item)
        db.commit()
        for item in created: db.refresh(item); _dispatch_request(background, item.id)
        return {"created": len(created), "request_ids": [str(x.id) for x in created]}
    except Exception as exc:
        db.rollback(); raise HTTPException(400, str(exc))

@router.post("/holidays/import")
async def import_holidays(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(None),
    mapping_json: str | None = Form(None),
    country_code: str | None = Form(None),
    import_mode: str = Form("upsert"),
    db: Session = Depends(get_db),
    _: User = Depends(require_pm),
):
    if not file.filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(400, "Upload a .csv or .xlsx file")
    raw_bytes = await file.read()
    mode = (import_mode or "upsert").strip().lower()
    try:
        headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet=sheet_name or "Holidays")
        if mapping_json:
            mapping = json.loads(mapping_json)
            headers, rows = apply_column_mapping(rows, mapping)
        items = parse_holiday_rows(headers, rows, default_country=(country_code or "SG"))
        if mode == "replace":
            cy_pairs = {(rec["country_code"], rec["holiday_date"].year) for rec in items}
            for cc, yr in cy_pairs:
                db.query(Holiday).filter(
                    Holiday.country_code == cc,
                    func.extract("year", Holiday.holiday_date) == yr,
                ).delete(synchronize_session=False)
            db.flush()
        imported = updated = skipped = 0
        countries: set[str] = set()
        for rec in items:
            countries.add(rec["country_code"])
            existing = db.query(Holiday).filter(
                Holiday.holiday_date == rec["holiday_date"],
                Holiday.country_code == rec["country_code"],
            ).first()
            if existing:
                if mode == "skip_duplicates":
                    skipped += 1
                    continue
                if rec["holiday_name"]:
                    existing.holiday_name = rec["holiday_name"]
                updated += 1
            else:
                db.add(Holiday(**rec))
                db.flush()
                imported += 1
        db.commit()
        return {"imported": imported, "updated": updated, "skipped": skipped, "imported_or_updated": imported + updated, "countries": sorted(countries)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))

@router.post("/webhooks/scheduling-request", status_code=202)
async def webhook_scheduling_request(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    body = await request.body()
    signature = request.headers.get("X-Scheduler-Signature", "")
    expected = hmac.new(settings.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected): raise HTTPException(401, "Invalid webhook signature")
    try: payload = SchedulingRequestCreate.model_validate_json(body)
    except Exception as exc: raise HTTPException(422, str(exc))
    item = SchedulingRequest(**payload.model_dump())
    db.add(item); db.commit(); db.refresh(item); _dispatch_request(background, item.id)
    return {"id": str(item.id), "status": item.status}


@router.get("/templates")
def list_templates(_: User = Depends(require_any)):
    return {"templates": [{"type": k, "filename": v[0], "columns": v[1]} for k, v in TEMPLATES.items()]}


@router.get("/templates/{template_type}")
def download_template(template_type: str, _: User = Depends(require_any)):
    try:
        filename, content = build_template_csv(template_type)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    return StreamingResponse(
        iter([content]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _sync_module_durations_from_topics(
    db: Session,
    module_codes: set[str] | list[str] | None = None,
    only_missing: bool = False,
) -> int:
    """Compute each module's duration_days from topic_templates (MAX - MIN session_day + 1)."""
    stmt = select(
        TopicTemplate.module_code,
        func.min(TopicTemplate.session_day),
        func.max(TopicTemplate.session_day),
    ).group_by(TopicTemplate.module_code)
    if module_codes:
        stmt = stmt.where(TopicTemplate.module_code.in_(list(module_codes)))
    day_spans = {
        mc: int(max_d) - int(min_d) + 1
        for mc, min_d, max_d in db.execute(stmt).all()
        if min_d is not None and max_d is not None
    }
    if not day_spans:
        return 0
    q_stmt = select(QualificationModule).where(
        QualificationModule.module_code.in_(list(day_spans.keys()))
    )
    updated = 0
    for mod in db.scalars(q_stmt).all():
        calc_days = day_spans.get(mod.module_code)
        if calc_days is None:
            continue
        if only_missing and mod.duration_days is not None:
            continue
        if mod.duration_days != calc_days:
            mod.duration_days = calc_days
            updated += 1
    return updated


@router.get("/qualifications")
def list_qualifications(db: Session = Depends(get_db), _: User = Depends(require_any)):
    if _sync_module_durations_from_topics(db, only_missing=True):
        db.commit()
    rows = db.scalars(select(Qualification).order_by(Qualification.code)).all()
    topic_counts = dict(
        db.execute(
            select(TopicTemplate.module_code, func.count()).group_by(TopicTemplate.module_code)
        ).all()
    )
    result = []
    for q in rows:
        mods = []
        missing_topics = []
        for m in q.modules:
            tc = int(topic_counts.get(m.module_code, 0))
            if tc == 0:
                missing_topics.append(m.module_code)
            mods.append({
                "id": str(m.id),
                "module_order": m.module_order,
                "module_code": m.module_code,
                "module_name": m.module_name,
                "duration_days": m.duration_days,
                "el_hours": float(m.el_hours),
                "fc_hours": float(m.fc_hours),
                "as_hours": float(m.as_hours),
                "pp_hours": float(m.pp_hours),
                "pi_hours": float(m.pi_hours),
                "ap_hours": float(m.ap_hours),
                "sa_hours": float(m.sa_hours),
                "total_hours": float(m.total_hours),
                "topic_count": tc,
            })
        result.append({
            "id": str(q.id),
            "code": q.code,
            "name": q.name,
            "mode": q.mode,
            "default_duration_months": q.default_duration_months,
            "default_duration_days": q.default_duration_days,
            "module_count": len(q.modules),
            "ready_modules_count": len(q.modules) - len(missing_topics),
            "missing_topic_modules": missing_topics,
            "modules": mods,
        })
    return result


@router.post("/qualifications", status_code=201)
def create_qualification(payload: QualificationCreate, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    existing = db.scalar(select(Qualification).where(Qualification.code == payload.code))
    if existing:
        raise HTTPException(409, f"Qualification '{payload.code}' already exists")
    qual = Qualification(
        code=payload.code,
        name=payload.name,
        mode=payload.mode,
        default_duration_months=payload.default_duration_months,
        default_duration_days=payload.default_duration_days,
        description=payload.description,
    )
    for mod in payload.modules:
        qual.modules.append(QualificationModule(**mod.model_dump()))
    db.add(qual)
    db.commit()
    db.refresh(qual)
    return {"id": str(qual.id), "code": qual.code, "module_count": len(qual.modules)}


@router.post("/import/analyze")
async def analyze_import_file(
    file: UploadFile = File(...),
    import_type: str = Form(...),
    sheet_name: str | None = Form(None),
    user_query: str | None = Form(None),
    _: User = Depends(require_pm),
):
    raw_bytes = await file.read()
    try:
        sheet_names = list_excel_sheets(file.filename, raw_bytes)
        default_pref = (
            "Learning Design " if import_type == "modules"
            else "Topics Master" if import_type == "topics"
            else "Holidays"
        )
        preferred = sheet_name or default_pref
        selected_sheet = preferred if (sheet_names and preferred in sheet_names) else (sheet_names[0] if sheet_names else None)
        headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet=selected_sheet)
        analysis = analyze_import_columns(
            import_type=import_type.strip().lower(),
            source_headers=headers,
            sample_rows=rows[:3],
            sheet_names=sheet_names,
            selected_sheet=selected_sheet,
            user_query=user_query,
        )
        # If Groq recommended a different sheet than the default and user didn't force one, re-read that sheet
        rec_sheet = analysis.get("recommended_sheet")
        if rec_sheet and rec_sheet != selected_sheet and rec_sheet in sheet_names and not sheet_name:
            selected_sheet = rec_sheet
            headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet=selected_sheet)
            analysis = analyze_import_columns(
                import_type=import_type.strip().lower(),
                source_headers=headers,
                sample_rows=rows[:3],
                sheet_names=sheet_names,
                selected_sheet=selected_sheet,
                user_query=user_query,
            )
        return {
            **analysis,
            "filename": file.filename,
            "sheet_names": sheet_names,
            "selected_sheet": selected_sheet,
            "source_headers": headers,
            "sample_rows": rows[:3],
            "row_count": len(rows),
        }
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.post("/import/preview")
async def preview_import_file(
    file: UploadFile = File(...),
    import_type: str = Form(...),
    qualification_code: str | None = Form(None),
    country_code: str | None = Form(None),
    sheet_name: str | None = Form(None),
    mapping_json: str | None = Form(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_pm),
):
    itype = (import_type or "").strip().lower()
    if itype not in ("modules", "topics", "holidays", "faculty"):
        raise HTTPException(400, f"Unsupported import_type '{import_type}'.")
    raw_bytes = await file.read()
    try:
        default_pref = (
            "Learning Design " if itype == "modules"
            else "Topics Master" if itype == "topics"
            else "Faculty" if itype == "faculty"
            else "Holidays"
        )
        headers, raw_rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet=sheet_name or default_pref)
        if mapping_json:
            mapping = json.loads(mapping_json)
            headers, raw_rows = apply_column_mapping(raw_rows, mapping)

        modules_affected: list[str] = []
        columns: list[str] = []
        preview_rows: list[dict] = []
        in_file_dups: list[dict] = []
        existing_db_count = 0

        if itype == "modules":
            raw_items = parse_modules_rows(headers, raw_rows)
            _, in_file_dups = detect_import_duplicates("modules", raw_items)
            existing_codes: set[str] = set()
            if qualification_code:
                qual = db.scalar(select(Qualification).where(Qualification.code == qualification_code))
                if qual:
                    existing_codes = {m.module_code.upper() for m in qual.modules}
            seen: set[str] = set()
            columns = ["module_order", "module_code", "module_name", "duration_days", "el_hours", "fc_hours", "as_hours", "pp_hours", "pi_hours", "ap_hours", "sa_hours", "total_hours"]
            for rec in raw_items:
                key = rec["module_code"].upper()
                is_dup = key in seen
                seen.add(key)
                in_db = key in existing_codes
                if not is_dup and in_db:
                    existing_db_count += 1
                preview_rows.append({
                    **{k: (float(v) if k.endswith("_hours") and v is not None else v) for k, v in rec.items()},
                    "_status": "EXISTS_IN_DB" if in_db else "NEW",
                    "_duplicate": is_dup,
                })
            modules_affected = sorted(seen)

        elif itype == "topics":
            raw_items = parse_topics_rows(headers, raw_rows)
            _, in_file_dups = detect_import_duplicates("topics", raw_items)
            mods = {rec["module_code"] for rec in raw_items}
            existing_keys: set[tuple] = set()
            if mods:
                for t in db.scalars(select(TopicTemplate).where(TopicTemplate.module_code.in_(list(mods)))).all():
                    if t.session_code:
                        existing_keys.add((t.module_code.upper(), t.session_code.upper()))
                    else:
                        existing_keys.add((t.module_code.upper(), t.session_day, t.session_order))
            seen_t: set[tuple] = set()
            columns = ["module_code", "session_day", "session_order", "session_code", "session_type", "delivery_mode", "topic_details", "duration_hours", "faculty_role"]
            for rec in raw_items:
                mc = rec["module_code"].upper()
                sc = (rec.get("session_code") or "").upper()
                key = (mc, sc) if sc else (mc, rec["session_day"], rec["session_order"])
                is_dup = key in seen_t
                seen_t.add(key)
                in_db = key in existing_keys
                if not is_dup and in_db:
                    existing_db_count += 1
                preview_rows.append({
                    **{k: (float(v) if k == "duration_hours" and v is not None else v) for k, v in rec.items()},
                    "_status": "EXISTS_IN_DB" if in_db else "NEW",
                    "_duplicate": is_dup,
                })
            modules_affected = sorted(mods)

        elif itype == "holidays":
            raw_items, _, in_file_dups = parse_holiday_rows(
                headers, raw_rows, default_country=(country_code or "SG"), return_duplicates=True
            )
            dates = {rec["holiday_date"] for rec in raw_items}
            existing_h: set[tuple] = set()
            if dates:
                for h in db.scalars(select(Holiday).where(Holiday.holiday_date.in_(list(dates)))).all():
                    existing_h.add((h.holiday_date.isoformat(), (h.country_code or "SG").upper()))
            seen_h: set[tuple] = set()
            columns = ["date", "name", "country_code"]
            for rec in raw_items:
                hd = rec["holiday_date"].isoformat()
                cc = (rec["country_code"] or "SG").upper()
                key = (hd, cc)
                is_dup = key in seen_h
                seen_h.add(key)
                in_db = key in existing_h
                if not is_dup and in_db:
                    existing_db_count += 1
                preview_rows.append({
                    "date": hd,
                    "name": rec.get("holiday_name") or "",
                    "country_code": cc,
                    "_status": "EXISTS_IN_DB" if in_db else "NEW",
                    "_duplicate": is_dup,
                })

        elif itype == "faculty":
            raw_items, _, in_file_dups = parse_faculty_rows(headers, raw_rows, return_duplicates=True)
            existing_names = {
                f.name.strip().lower() for f in db.scalars(select(FacultyMember)).all()
            }
            seen_f: set[str] = set()
            columns = ["name", "role", "email", "active"]
            for rec in raw_items:
                key = rec["name"].strip().lower()
                is_dup = key in seen_f
                seen_f.add(key)
                in_db = key in existing_names
                if not is_dup and in_db:
                    existing_db_count += 1
                preview_rows.append({
                    "name": rec["name"],
                    "role": rec["role"],
                    "email": rec.get("email") or "",
                    "active": "ACTIVE" if rec.get("active", True) else "INACTIVE",
                    "_status": "EXISTS_IN_DB" if in_db else "NEW",
                    "_duplicate": is_dup,
                })

        unique_total = len(preview_rows) - len(in_file_dups)
        return {
            "import_type": itype,
            "filename": file.filename,
            "total_rows": len(preview_rows),
            "new_count": max(0, unique_total - existing_db_count),
            "existing_db_count": existing_db_count,
            "in_file_duplicates": in_file_dups,
            "modules_affected": modules_affected,
            "columns": columns,
            "rows": preview_rows,
        }
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.post("/qualifications/{code}/import-modules")
async def import_qualification_modules(
    code: str,
    file: UploadFile = File(...),
    sheet_name: str | None = Form(None),
    mapping_json: str | None = Form(None),
    import_mode: str = Form("upsert"),
    db: Session = Depends(get_db),
    _: User = Depends(require_pm),
):
    qual = db.scalar(select(Qualification).where(Qualification.code == code))
    if not qual:
        raise HTTPException(404, f"Qualification '{code}' not found")
    raw_bytes = await file.read()
    mode = (import_mode or "upsert").strip().lower()
    try:
        headers, rows = read_tabular_upload(
            file.filename, raw_bytes, preferred_sheet=sheet_name or "Learning Design "
        )
        if mapping_json:
            mapping = json.loads(mapping_json)
            headers, rows = apply_column_mapping(rows, mapping)
        items, _ = detect_import_duplicates("modules", parse_modules_rows(headers, rows))
        if mode == "replace":
            db.query(QualificationModule).filter(QualificationModule.qualification_id == qual.id).delete()
            db.flush()
        imported = updated = skipped = 0
        for rec in items:
            existing = db.scalar(
                select(QualificationModule).where(
                    QualificationModule.qualification_id == qual.id,
                    QualificationModule.module_code == rec["module_code"],
                )
            )
            if existing:
                if mode == "skip_duplicates":
                    skipped += 1
                    continue
                for k, v in rec.items():
                    setattr(existing, k, v)
                updated += 1
            else:
                db.add(QualificationModule(qualification_id=qual.id, **rec))
                imported += 1
        db.flush()
        _sync_module_durations_from_topics(
            db, module_codes={rec["module_code"] for rec in items}, only_missing=True
        )
        db.commit()
        return {
            "qualification": code,
            "imported": imported,
            "updated": updated,
            "skipped": skipped,
            "imported_or_updated": imported + updated,
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


@router.get("/topics")
def list_topics(module_code: str, db: Session = Depends(get_db), _: User = Depends(require_any)):
    rows = db.scalars(
        select(TopicTemplate)
        .where(TopicTemplate.module_code == module_code)
        .order_by(TopicTemplate.session_day, TopicTemplate.session_order)
    ).all()
    return [
        {
            "id": str(t.id),
            "module_code": t.module_code,
            "session_order": t.session_order,
            "session_day": t.session_day,
            "session_code": t.session_code,
            "session_type": t.session_type,
            "delivery_mode": t.delivery_mode,
            "topic_details": t.topic_details,
            "duration_hours": float(t.duration_hours),
            "faculty_role": t.faculty_role,
        }
        for t in rows
    ]


@router.patch("/topics/{topic_id}")
def update_topic(topic_id: uuid.UUID, payload: dict, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    t = db.get(TopicTemplate, topic_id)
    if not t:
        raise HTTPException(404, "Topic not found")
    allowed = {"session_day", "session_order", "session_code", "session_type", "delivery_mode", "topic_details", "duration_hours", "faculty_role"}
    for key, val in payload.items():
        if key in allowed:
            if key in ("session_day", "session_order") and val not in (None, ""):
                val = int(val)
            elif key == "duration_hours" and val not in (None, ""):
                val = float(val)
            setattr(t, key, val)
    if "session_day" in payload:
        db.flush()
        _sync_module_durations_from_topics(db, module_codes={t.module_code}, only_missing=False)
    db.commit()
    db.refresh(t)
    return {"id": str(t.id), "updated": True}


@router.post("/qualifications/{code}/sync-durations")
def sync_qualification_durations(code: str, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    qual = db.scalar(select(Qualification).where(Qualification.code == code))
    if not qual:
        raise HTTPException(404, f"Qualification '{code}' not found")
    mod_codes = {m.module_code for m in qual.modules}
    updated = _sync_module_durations_from_topics(db, module_codes=mod_codes, only_missing=False)
    db.commit()
    db.refresh(qual)
    return {
        "qualification": code,
        "updated": updated,
        "modules": [
            {"module_code": m.module_code, "duration_days": m.duration_days}
            for m in qual.modules
        ],
    }


@router.get("/holidays")
def list_holidays(
    country_code: str | None = None,
    year: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_any),
):
    stmt = select(Holiday).order_by(Holiday.holiday_date, Holiday.country_code)
    if country_code and country_code.strip().upper() != "ALL":
        codes = [c.strip().upper() for c in country_code.split(",") if c.strip()]
        if codes:
            stmt = stmt.where(Holiday.country_code.in_(codes))
    if year is not None:
        stmt = stmt.where(func.extract("year", Holiday.holiday_date) == year)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": h.id,
            "date": h.holiday_date.isoformat(),
            "name": h.holiday_name,
            "country_code": h.country_code or "SG",
        }
        for h in rows
    ]


@router.post("/holidays", status_code=201)
async def create_holiday(request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    data = await request.json()
    date_raw = str(data.get("date") or "").strip()
    if not date_raw:
        raise HTTPException(400, "Holiday 'date' is required (YYYY-MM-DD).")
    try:
        hdate = date.fromisoformat(date_raw)
    except ValueError:
        raise HTTPException(400, f"Invalid date format '{date_raw}'. Use YYYY-MM-DD.")
    hname = str(data.get("name") or "").strip() or None
    ccode = str(data.get("country_code") or "SG").strip().upper()[:10]
    existing = db.scalar(
        select(Holiday).where(Holiday.holiday_date == hdate, Holiday.country_code == ccode)
    )
    if existing:
        existing.holiday_name = hname
        db.commit()
        db.refresh(existing)
        return {
            "id": existing.id,
            "date": existing.holiday_date.isoformat(),
            "name": existing.holiday_name,
            "country_code": existing.country_code,
            "created": False,
        }
    row = Holiday(holiday_date=hdate, holiday_name=hname, country_code=ccode)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "date": row.holiday_date.isoformat(),
        "name": row.holiday_name,
        "country_code": row.country_code,
        "created": True,
    }


@router.patch("/holidays/{holiday_id}")
async def update_holiday(holiday_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    h = db.get(Holiday, holiday_id)
    if not h:
        raise HTTPException(404, "Holiday not found")
    data = await request.json()
    new_date = h.holiday_date
    new_country = h.country_code or "SG"
    if "date" in data and str(data["date"]).strip():
        try:
            new_date = date.fromisoformat(str(data["date"]).strip())
        except ValueError:
            raise HTTPException(400, f"Invalid date format '{data['date']}'. Use YYYY-MM-DD.")
    if "country_code" in data and str(data["country_code"]).strip():
        new_country = str(data["country_code"]).strip().upper()[:10]
    conflict = db.scalar(
        select(Holiday).where(
            Holiday.id != holiday_id,
            Holiday.holiday_date == new_date,
            Holiday.country_code == new_country,
        )
    )
    if conflict:
        raise HTTPException(
            409,
            f"A holiday already exists for {new_country} on {new_date.isoformat()}.",
        )
    h.holiday_date = new_date
    h.country_code = new_country
    if "name" in data:
        h.holiday_name = str(data.get("name") or "").strip() or None
    db.commit()
    db.refresh(h)
    return {
        "id": h.id,
        "date": h.holiday_date.isoformat(),
        "name": h.holiday_name,
        "country_code": h.country_code,
        "updated": True,
    }


@router.post("/holidays/fetch-groq")
async def fetch_holidays_groq_endpoint(request: Request, _: User = Depends(require_pm)):
    data = await request.json()
    country = str(data.get("country") or "").strip()
    year_raw = data.get("year")
    if not country or not year_raw:
        raise HTTPException(400, "Both 'country' and 'year' are required.")
    try:
        return fetch_holidays_with_groq(country, int(year_raw))
    except Exception as exc:
        raise HTTPException(400, f"Groq holiday lookup failed: {exc}")


@router.post("/holidays/save-batch")
async def save_holidays_batch(request: Request, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    data = await request.json()
    items = data.get("holidays") or []
    if not items:
        raise HTTPException(400, "No holidays provided to save.")
    imported = updated = 0
    countries: set[str] = set()
    try:
        for item in items:
            hdate = date.fromisoformat(str(item["date"]).strip())
            hname = str(item.get("name") or "").strip() or None
            ccode = str(item.get("country_code") or "SG").strip().upper()[:10]
            countries.add(ccode)
            existing = db.scalar(
                select(Holiday).where(
                    Holiday.holiday_date == hdate,
                    Holiday.country_code == ccode,
                )
            )
            if existing:
                existing.holiday_name = hname
                updated += 1
            else:
                db.add(Holiday(holiday_date=hdate, holiday_name=hname, country_code=ccode))
                imported += 1
        db.commit()
        return {"imported": imported, "updated": updated, "countries": sorted(countries)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


@router.patch("/modules/{module_id}")
def update_module(module_id: uuid.UUID, payload: dict, db: Session = Depends(get_db), _: User = Depends(require_pm)):
    m = db.get(QualificationModule, module_id)
    if not m:
        raise HTTPException(404, "Module not found")
    allowed = {
        "module_order", "module_name", "duration_days",
        "el_hours", "fc_hours", "as_hours", "pp_hours", "pi_hours", "ap_hours", "sa_hours",
        "total_hours",
    }
    for key, val in payload.items():
        if key not in allowed:
            continue
        if key in ("module_order", "duration_days"):
            val = int(val) if val not in (None, "") else None
        elif key.endswith("_hours"):
            val = float(val) if val not in (None, "") else 0.0
        setattr(m, key, val)
    if "total_hours" not in payload and any(k.endswith("_hours") for k in payload):
        m.total_hours = round(
            float(m.el_hours or 0) + float(m.fc_hours or 0) + float(m.as_hours or 0) +
            float(m.pp_hours or 0) + float(m.pi_hours or 0) + float(m.ap_hours or 0) +
            float(m.sa_hours or 0),
            2,
        )
    db.commit()
    db.refresh(m)
    return {"id": str(m.id), "updated": True}


@router.post("/topics/import")
async def import_topics(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(None),
    mapping_json: str | None = Form(None),
    import_mode: str = Form("replace"),
    db: Session = Depends(get_db),
    _: User = Depends(require_pm),
):
    raw_bytes = await file.read()
    mode = (import_mode or "replace").strip().lower()
    try:
        headers, rows = read_tabular_upload(
            file.filename, raw_bytes, preferred_sheet=sheet_name or "Topics Master"
        )
        if mapping_json:
            mapping = json.loads(mapping_json)
            headers, rows = apply_column_mapping(rows, mapping)
        items, _ = detect_import_duplicates("topics", parse_topics_rows(headers, rows))
        modules_touched = {rec["module_code"] for rec in items}
        imported = updated = skipped = 0
        if mode == "replace":
            for mod_code in modules_touched:
                db.query(TopicTemplate).filter(TopicTemplate.module_code == mod_code).delete()
            db.flush()
            for rec in items:
                db.add(TopicTemplate(**rec))
                imported += 1
        else:
            existing_map: dict[tuple, TopicTemplate] = {}
            if modules_touched:
                for t in db.scalars(select(TopicTemplate).where(TopicTemplate.module_code.in_(list(modules_touched)))).all():
                    k = (t.module_code.upper(), t.session_code.upper()) if t.session_code else (t.module_code.upper(), t.session_day, t.session_order)
                    existing_map[k] = t
            for rec in items:
                mc = rec["module_code"].upper()
                sc = (rec.get("session_code") or "").upper()
                k = (mc, sc) if sc else (mc, rec["session_day"], rec["session_order"])
                existing = existing_map.get(k)
                if existing:
                    if mode == "skip_duplicates":
                        skipped += 1
                        continue
                    for fk, fv in rec.items():
                        setattr(existing, fk, fv)
                    updated += 1
                else:
                    db.add(TopicTemplate(**rec))
                    imported += 1
        db.flush()
        durations_updated = _sync_module_durations_from_topics(
            db, module_codes=modules_touched, only_missing=False
        )
        db.commit()
        return {
            "imported": imported,
            "updated": updated,
            "skipped": skipped,
            "modules_updated": sorted(modules_touched),
            "durations_updated": durations_updated,
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


@router.post("/requests/import-module-csv", status_code=202)
async def import_module_csv(background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db), _: User = Depends(require_pm)):
    raw_bytes = await file.read()
    try:
        headers, rows = read_tabular_upload(file.filename, raw_bytes)
        items = parse_module_request_rows(headers, rows)
        created = []
        for rec in items:
            is_weekend = "weekend" in rec["schedule_type"].lower()
            item = SchedulingRequest(
                request_type="MODULE",
                module_code=rec["module_code"],
                soc_date=rec["soc_date"],
                duration_days=rec["duration_days"],
                schedule_type=rec["schedule_type"],
                sync_session_days=["Saturday", "Sunday"] if is_weekend else ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                async_session_days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                weekday_timing="19:00-22:00",
                weekend_timing="14:00-17:00",
                source_system="MODULE_CSV_IMPORT",
            )
            db.add(item)
            created.append(item)
        db.commit()
        for item in created:
            db.refresh(item)
            _dispatch_request(background, item.id)
        return {"created": len(created), "request_ids": [str(x.id) for x in created]}
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


# ==============================================================================
# ADMIN-ONLY MANAGEMENT ENDPOINTS (Requires role = ADMIN)
# ==============================================================================

# --- a) User Management ---

@router.get("/admin/users")
def admin_list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    rows = db.scalars(select(User).order_by(User.created_at)).all()
    return [
        {
            "id": str(u.id),
            "username": u.username,
            "display_name": u.display_name,
            "email": u.email or "",
            "role": u.role,
            "active": bool(u.active),
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
        for u in rows
    ]


@router.post("/admin/users", status_code=201)
async def admin_create_user(request: Request, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    data = await request.json()
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    role = str(data.get("role") or "LA").strip().upper()
    display_name = str(data.get("display_name") or username).strip()
    email = str(data.get("email") or "").strip() or None
    if not username:
        raise HTTPException(400, "Username is required.")
    if len(password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters.")
    if role not in VALID_ROLES:
        raise HTTPException(400, f"Invalid role '{role}'. Must be one of: {', '.join(VALID_ROLES)}.")
    dup = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
    if dup:
        raise HTTPException(409, f"Username '{username}' already exists.")
    u = User(
        username=username,
        display_name=display_name,
        email=email,
        password_hash=hash_password(password),
        role=role,
        active=bool(data.get("active", True)),
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return {
        "id": str(u.id),
        "username": u.username,
        "display_name": u.display_name,
        "email": u.email or "",
        "role": u.role,
        "active": bool(u.active),
    }


@router.patch("/admin/users/{user_id}")
async def admin_update_user(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    data = await request.json()
    if "role" in data:
        new_role = str(data["role"]).strip().upper()
        if new_role not in VALID_ROLES:
            raise HTTPException(400, f"Invalid role '{new_role}'.")
        if u.id == current_user.id and new_role != "ADMIN":
            raise HTTPException(400, "You cannot demote your own Admin account.")
        u.role = new_role
    if "active" in data:
        new_active = bool(data["active"])
        if u.id == current_user.id and not new_active:
            raise HTTPException(400, "You cannot deactivate your own Admin account.")
        u.active = new_active
    if "display_name" in data:
        u.display_name = str(data["display_name"] or u.username).strip()
    if "email" in data:
        u.email = str(data.get("email") or "").strip() or None
    if data.get("password"):
        new_pw = str(data["password"])
        if len(new_pw) < 6:
            raise HTTPException(400, "Password must be at least 6 characters.")
        u.password_hash = hash_password(new_pw)
    db.commit()
    db.refresh(u)
    return {"id": str(u.id), "updated": True}


@router.delete("/admin/users/{user_id}")
def admin_delete_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if user_id == current_user.id:
        raise HTTPException(400, "You cannot delete your own Admin account.")
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    db.delete(u)
    db.commit()
    return {"id": str(user_id), "deleted": True}


# --- b) Qualification Management ---

@router.patch("/admin/qualifications/{qual_id}")
async def admin_update_qualification(
    qual_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = db.get(Qualification, qual_id)
    if not q:
        raise HTTPException(404, "Qualification not found.")
    data = await request.json()
    if "code" in data:
        new_code = str(data["code"] or "").strip().upper()
        if not new_code:
            raise HTTPException(400, "Qualification code cannot be empty.")
        dup = db.scalar(
            select(Qualification).where(
                Qualification.id != qual_id,
                func.lower(Qualification.code) == new_code.lower(),
            )
        )
        if dup:
            raise HTTPException(409, f"Qualification code '{new_code}' already exists.")
        q.code = new_code
    if "name" in data:
        q.name = str(data["name"] or q.code).strip()
    if "mode" in data:
        q.mode = str(data["mode"] or "Full-Time").strip()
    if "default_duration_months" in data:
        v = data["default_duration_months"]
        q.default_duration_months = int(v) if v not in (None, "") else None
    if "default_duration_days" in data:
        v = data["default_duration_days"]
        q.default_duration_days = int(v) if v not in (None, "") else None
    if "description" in data:
        q.description = str(data.get("description") or "").strip() or None
    db.commit()
    db.refresh(q)
    return {"id": str(q.id), "updated": True}


@router.delete("/admin/qualifications/{qual_id}")
def admin_delete_qualification(
    qual_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = db.get(Qualification, qual_id)
    if not q:
        raise HTTPException(404, "Qualification not found.")
    mod_codes = {m.module_code for m in q.modules}
    other_codes = {
        mc for (mc,) in db.execute(
            select(QualificationModule.module_code).where(
                QualificationModule.qualification_id != qual_id,
                QualificationModule.module_code.in_(list(mod_codes)),
            )
        ).all()
    } if mod_codes else set()
    exclusive_codes = mod_codes - other_codes
    topics_cleaned = 0
    if exclusive_codes:
        topics_cleaned = db.query(TopicTemplate).filter(
            TopicTemplate.module_code.in_(list(exclusive_codes))
        ).delete(synchronize_session=False)
    db.delete(q)
    db.commit()
    return {"id": str(qual_id), "deleted": True, "topics_cleaned": topics_cleaned}


# --- c) Modules Management ---

@router.post("/admin/qualifications/{qual_id}/modules", status_code=201)
async def admin_create_module(
    qual_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = db.get(Qualification, qual_id)
    if not q:
        raise HTTPException(404, "Qualification not found.")
    data = await request.json()
    mod_code = str(data.get("module_code") or "").strip().upper()
    mod_name = str(data.get("module_name") or mod_code).strip()
    if not mod_code:
        raise HTTPException(400, "Module code is required.")
    dup = db.scalar(
        select(QualificationModule).where(
            QualificationModule.qualification_id == qual_id,
            QualificationModule.module_code == mod_code,
        )
    )
    if dup:
        raise HTTPException(409, f"Module '{mod_code}' already exists in this qualification.")

    def _f(key: str) -> float:
        v = data.get(key)
        return float(v) if v not in (None, "") else 0.0

    el, fc, as_h, pp, pi, ap, sa = (
        _f("el_hours"), _f("fc_hours"), _f("as_hours"),
        _f("pp_hours"), _f("pi_hours"), _f("ap_hours"), _f("sa_hours"),
    )
    total = round(el + fc + as_h + pp + pi + ap + sa, 2)
    dur_raw = data.get("duration_days")
    ord_raw = data.get("module_order")
    m = QualificationModule(
        qualification_id=qual_id,
        module_order=int(ord_raw) if ord_raw not in (None, "") else len(q.modules) + 1,
        module_code=mod_code,
        module_name=mod_name,
        duration_days=int(dur_raw) if dur_raw not in (None, "") else None,
        el_hours=el, fc_hours=fc, as_hours=as_h,
        pp_hours=pp, pi_hours=pi, ap_hours=ap, sa_hours=sa,
        total_hours=total,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return {"id": str(m.id), "module_code": m.module_code, "created": True}


@router.delete("/admin/modules/{module_id}")
def admin_delete_module(
    module_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    m = db.get(QualificationModule, module_id)
    if not m:
        raise HTTPException(404, "Module not found.")
    mod_code = m.module_code
    still_used = db.scalar(
        select(func.count()).select_from(QualificationModule).where(
            QualificationModule.id != module_id,
            QualificationModule.module_code == mod_code,
        )
    ) or 0
    topics_cleaned = 0
    if still_used == 0:
        topics_cleaned = db.query(TopicTemplate).filter(
            TopicTemplate.module_code == mod_code
        ).delete(synchronize_session=False)
    db.delete(m)
    db.commit()
    return {"id": str(module_id), "deleted": True, "topics_cleaned": topics_cleaned}


# --- d) Topics Management ---

@router.post("/admin/topics", status_code=201)
async def admin_create_topic(
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    data = await request.json()
    mod_code = str(data.get("module_code") or "").strip().upper()
    if not mod_code:
        raise HTTPException(400, "Module code is required.")
    details = str(data.get("topic_details") or "").strip()
    if not details:
        raise HTTPException(400, "Topic details are required.")
    t = TopicTemplate(
        module_code=mod_code,
        session_day=int(data.get("session_day") or 1),
        session_order=int(data.get("session_order") or 1),
        session_code=str(data.get("session_code") or "").strip() or None,
        session_type=str(data.get("session_type") or "FC").strip().upper(),
        delivery_mode=str(data.get("delivery_mode") or "SYNC").strip()[:40],
        topic_details=details,
        duration_hours=float(data.get("duration_hours") or 0),
        faculty_role=str(data.get("faculty_role") or "").strip() or None,
    )
    db.add(t)
    db.flush()
    _sync_module_durations_from_topics(db, module_codes={mod_code}, only_missing=False)
    db.commit()
    db.refresh(t)
    return {"id": str(t.id), "created": True}


@router.delete("/admin/topics/{topic_id}")
def admin_delete_topic(
    topic_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    t = db.get(TopicTemplate, topic_id)
    if not t:
        raise HTTPException(404, "Topic not found.")
    mod_code = t.module_code
    db.delete(t)
    db.flush()
    _sync_module_durations_from_topics(db, module_codes={mod_code}, only_missing=False)
    db.commit()
    return {"id": str(topic_id), "deleted": True}


@router.delete("/admin/topics")
def admin_clear_module_topics(
    module_code: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    deleted = db.query(TopicTemplate).filter(TopicTemplate.module_code == module_code).delete()
    db.query(QualificationModule).filter(QualificationModule.module_code == module_code).update(
        {"duration_days": None}, synchronize_session=False
    )
    db.commit()
    return {"module_code": module_code, "deleted_count": deleted}


# --- e) Schedule Management ---

@router.delete("/admin/requests/{request_id}")
def admin_force_delete_request(
    request_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Scheduling request not found.")
    db.query(AgentExecutionLog).filter(AgentExecutionLog.request_id == request_id).delete()
    db.delete(r)
    db.commit()
    return {"id": str(request_id), "deleted": True}


@router.patch("/admin/requests/{request_id}/status")
async def admin_update_request_status(
    request_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Scheduling request not found.")
    data = await request.json()
    new_status = str(data.get("status") or "").strip().upper()
    if new_status not in ("SCHEDULED", "ARCHIVED", "REVIEW_REQUIRED", "FAILED"):
        raise HTTPException(400, f"Invalid status '{new_status}'.")
    r.status = new_status
    db.commit()
    return {"id": str(r.id), "status": r.status}
