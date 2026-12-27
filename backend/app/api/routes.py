import hashlib, hmac, json, uuid, csv, io
from datetime import date, datetime
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, UploadFile, File, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import select
from openpyxl import load_workbook
from app.db.database import get_db, SessionLocal
from app.db.models import (
    Qualification, QualificationModule, TopicTemplate, SchedulingRequest, ScheduledSession, ScheduleOutput, Holiday, AgentExecutionLog
)
from app.schemas.request import QualificationCreate, SchedulingRequestCreate
from app.agents.orchestrator import execute
from app.services.export_service import export_by_format, export_request
from app.services.template_service import TEMPLATES, build_template_csv
from app.services.import_service import (
    parse_holiday_rows,
    parse_module_request_rows,
    parse_modules_rows,
    parse_topics_rows,
    read_tabular_upload,
)
from app.core.config import settings

router = APIRouter(prefix="/api/v1", tags=["Scheduler"])

def _load_users() -> dict[str, dict[str, str]]:
    import os
    pm_user = os.getenv("PM_USERNAME", "Jey").strip()
    pm_pass = os.getenv("PM_PASSWORD", "CLaaS2SaaS")
    la_user = os.getenv("LA_USERNAME", "LA").strip()
    la_pass = os.getenv("LA_PASSWORD", "CLaaS2SaaS")
    return {
        pm_user.lower(): {"username": pm_user, "password": pm_pass, "role": "PM", "display_name": "Project Manager (PM)"},
        la_user.lower(): {"username": la_user, "password": la_pass, "role": "LA", "display_name": "Learning Associate (LA)"},
    }


@router.post("/auth/login")
async def login(request: Request):
    import secrets
    data = await request.json()
    username = str(data.get("username") or "").strip().lower()
    password = str(data.get("password") or "")
    user = _load_users().get(username)
    if not user or not hmac.compare_digest(password, user["password"]):
        raise HTTPException(401, "Invalid username or password.")
    return {
        "token": secrets.token_urlsafe(24),
        "username": user["username"],
        "role": user["role"],
        "display_name": user["display_name"],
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
def create_request(payload: SchedulingRequestCreate, background: BackgroundTasks, db: Session = Depends(get_db)):
    item = SchedulingRequest(**payload.model_dump())
    db.add(item); db.commit(); db.refresh(item)
    _dispatch_request(background, item.id)
    db.refresh(item)
    return {"id": str(item.id), "status": item.status, "message": "Request accepted; orchestration started."}

@router.get("/requests")
def list_requests(db: Session = Depends(get_db)):
    rows = db.scalars(select(SchedulingRequest).order_by(SchedulingRequest.created_at.desc())).all()
    return [{"id": str(r.id), "request_type": r.request_type, "course_name": r.course_name, "module_code": r.module_code,
             "mode": r.mode, "soc_date": r.soc_date, "eoc_date": r.eoc_date,
             "duration_months": r.duration_months, "duration_days": r.duration_days, "status": r.status} for r in rows]

@router.get("/requests/{request_id}")
def get_request(request_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(SchedulingRequest, request_id)
    if not r: raise HTTPException(404, "Request not found")
    return {"id": str(r.id), "request_type": r.request_type, "course_name": r.course_name, "module_code": r.module_code,
            "mode": r.mode, "soc_date": r.soc_date, "eoc_date": r.eoc_date,
            "duration_months": r.duration_months, "duration_days": r.duration_days, "status": r.status,
            "schedule_type": r.schedule_type,
            "sync_session_days": r.sync_session_days or [],
            "async_session_days": r.async_session_days or [],
            "weekday_timing": r.weekday_timing or "",
            "weekend_timing": r.weekend_timing or "",
            "sessions": [{"id": str(s.id), "session_number": s.session_number, "date": s.session_date, "day": s.day_name,
                          "mode": s.session_mode, "start_time": s.start_time, "end_time": s.end_time,
                          "module_code": s.module_code, "module_name": s.module_name,
                          "session_code": s.session_code, "session_type": s.session_type,
                          "session_details": s.session_details, "faculty_name": s.faculty_name,
                          "duration_hours": float(s.duration_hours) if s.duration_hours is not None else None}
                         for s in sorted(r.sessions, key=lambda x: (x.session_date, x.session_number))]}


@router.patch("/requests/{request_id}")
async def update_request(request_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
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
    db.commit()
    db.refresh(r)
    return {"id": str(r.id), "updated": True}


@router.patch("/sessions/{session_id}")
async def update_session(session_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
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
    return {"id": str(sess.id), "updated": True}


@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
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
def rerun_request(request_id: uuid.UUID, background: BackgroundTasks, db: Session = Depends(get_db)):
    if not db.get(SchedulingRequest, request_id): raise HTTPException(404, "Request not found")
    _dispatch_request(background, request_id)
    return {"id": str(request_id), "message": "Scheduling rerun accepted."}


@router.post("/requests/{request_id}/archive")
def archive_request(request_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.status != "SCHEDULED":
        raise HTTPException(400, "Only SCHEDULED requests can be archived. Drafts can be deleted.")
    r.status = "ARCHIVED"
    db.commit()
    return {"id": str(r.id), "status": r.status}


@router.post("/requests/{request_id}/restore")
def restore_request(request_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.status != "ARCHIVED":
        raise HTTPException(400, "Only ARCHIVED requests can be restored.")
    r.status = "SCHEDULED"
    db.commit()
    return {"id": str(r.id), "status": r.status}


@router.delete("/requests/{request_id}")
def delete_request(request_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(SchedulingRequest, request_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.status == "SCHEDULED":
        raise HTTPException(400, "SCHEDULED requests cannot be deleted permanently. Archive them instead.")
    db.delete(r)
    db.commit()
    return {"id": str(request_id), "deleted": True}

@router.get("/requests/{request_id}/export")
def download_export(
    request_id: uuid.UUID,
    format: str = "excel",
    module_code: str | None = None,
    db: Session = Depends(get_db),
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


@router.get("/requests/{request_id}/outputs")
def list_outputs(request_id: uuid.UUID, db: Session = Depends(get_db)):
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
def get_logs(request_id: uuid.UUID, db: Session = Depends(get_db)):
    rows = db.scalars(select(AgentExecutionLog).where(AgentExecutionLog.request_id == request_id).order_by(AgentExecutionLog.created_at)).all()
    return [{"agent": x.agent_name, "action": x.action, "outcome": x.outcome, "details": x.details, "created_at": x.created_at} for x in rows]

@router.post("/requests/import-course-csv", status_code=202)
async def import_course_csv(request: Request, background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db)):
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
async def import_holidays(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(400, "Upload a .csv or .xlsx file")
    raw_bytes = await file.read()
    try:
        headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet="Holidays")
        items = parse_holiday_rows(headers, rows)
        count = 0
        for rec in items:
            existing = db.query(Holiday).filter(Holiday.holiday_date == rec["holiday_date"]).first()
            if existing:
                existing.holiday_name = rec["holiday_name"]
                existing.country_code = rec["country_code"]
            else:
                db.add(Holiday(**rec))
            count += 1
        db.commit()
        return {"imported_or_updated": count}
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
def list_templates():
    return {"templates": [{"type": k, "filename": v[0], "columns": v[1]} for k, v in TEMPLATES.items()]}


@router.get("/templates/{template_type}")
def download_template(template_type: str):
    try:
        filename, content = build_template_csv(template_type)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    return StreamingResponse(
        iter([content]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/qualifications")
def list_qualifications(db: Session = Depends(get_db)):
    from sqlalchemy import func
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
def create_qualification(payload: QualificationCreate, db: Session = Depends(get_db)):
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


@router.post("/qualifications/{code}/import-modules")
async def import_qualification_modules(code: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    qual = db.scalar(select(Qualification).where(Qualification.code == code))
    if not qual:
        raise HTTPException(404, f"Qualification '{code}' not found")
    raw_bytes = await file.read()
    try:
        headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet="Learning Design ")
        items = parse_modules_rows(headers, rows)
        count = 0
        for rec in items:
            existing = db.scalar(
                select(QualificationModule).where(
                    QualificationModule.qualification_id == qual.id,
                    QualificationModule.module_code == rec["module_code"],
                )
            )
            if existing:
                for k, v in rec.items():
                    setattr(existing, k, v)
            else:
                db.add(QualificationModule(qualification_id=qual.id, **rec))
            count += 1
        db.commit()
        return {"qualification": code, "imported_or_updated": count}
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


@router.get("/topics")
def list_topics(module_code: str, db: Session = Depends(get_db)):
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
def update_topic(topic_id: uuid.UUID, payload: dict, db: Session = Depends(get_db)):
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
    db.commit()
    db.refresh(t)
    return {"id": str(t.id), "updated": True}


@router.get("/holidays")
def list_holidays(country_code: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Holiday).order_by(Holiday.holiday_date)
    if country_code:
        stmt = stmt.where(Holiday.country_code == country_code.upper())
    rows = db.scalars(stmt).all()
    return [
        {
            "date": h.holiday_date.isoformat(),
            "name": h.holiday_name,
            "country_code": h.country_code or "SG",
        }
        for h in rows
    ]


@router.patch("/modules/{module_id}")
def update_module(module_id: uuid.UUID, payload: dict, db: Session = Depends(get_db)):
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
    db.commit()
    db.refresh(m)
    return {"id": str(m.id), "updated": True}


@router.post("/topics/import")
async def import_topics(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw_bytes = await file.read()
    try:
        headers, rows = read_tabular_upload(file.filename, raw_bytes, preferred_sheet="Topics Master")
        items = parse_topics_rows(headers, rows)
        modules_touched = {rec["module_code"] for rec in items}
        for mod_code in modules_touched:
            db.query(TopicTemplate).filter(TopicTemplate.module_code == mod_code).delete()
        for rec in items:
            db.add(TopicTemplate(**rec))
        db.commit()
        return {"imported": len(items), "modules_updated": sorted(modules_touched)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


@router.post("/requests/import-module-csv", status_code=202)
async def import_module_csv(background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db)):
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
