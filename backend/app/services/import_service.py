"""CSV / Excel import service for Qualification Modules, Topics Master, Holidays, and Module Requests."""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.services.scheduling_engine import as_hours, norm

DATE_FORMATS = ("%Y-%m-%d", "%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y")


def parse_flexible_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        raise ValueError("Date value is empty")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {value!r}")


def _to_decimal(value: Any) -> Decimal:
    if value is None or str(value).strip() == "":
        return Decimal("0")
    hrs = as_hours(value)
    if hrs is not None:
        return Decimal(str(round(hrs, 2)))
    return Decimal(str(value).strip())


def _read_rows_from_csv(raw_bytes: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip() for h in (reader.fieldnames or [])]
    rows = [{k.strip(): v for k, v in row.items() if k is not None} for row in reader]
    return headers, rows


def _read_rows_from_xlsx(raw_bytes: bytes, preferred_sheet: str | None = None) -> tuple[list[str], list[dict[str, Any]]]:
    wb = load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
    try:
        sheet_name = preferred_sheet if (preferred_sheet and preferred_sheet in wb.sheetnames) else wb.sheetnames[0]
        ws = wb[sheet_name]
        iter_rows = ws.iter_rows(values_only=True)
        raw_headers = next(iter_rows, None)
        if not raw_headers:
            return [], []
        headers = [str(h).strip() if h is not None else "" for h in raw_headers]
        rows: list[dict[str, Any]] = []
        for values in iter_rows:
            if not any(v is not None and str(v).strip() != "" for v in values):
                continue
            row = {headers[i]: values[i] for i in range(min(len(headers), len(values))) if headers[i]}
            rows.append(row)
        return headers, rows
    finally:
        wb.close()


def read_tabular_upload(filename: str, raw_bytes: bytes, preferred_sheet: str | None = None) -> tuple[list[str], list[dict[str, Any]]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        return _read_rows_from_csv(raw_bytes)
    if lower.endswith(".xlsx"):
        return _read_rows_from_xlsx(raw_bytes, preferred_sheet=preferred_sheet)
    raise ValueError("Only .csv and .xlsx files are supported.")


def parse_modules_rows(headers: list[str], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    required = {"module_order", "module_code", "module_name"}
    missing = required - set(headers)
    if missing:
        raise ValueError(f"Modules import missing columns: {', '.join(sorted(missing))}")
    parsed: list[dict[str, Any]] = []
    for row in rows:
        code = str(row.get("module_code") or "").strip()
        if not code:
            continue
        el = _to_decimal(row.get("el_hours"))
        fc = _to_decimal(row.get("fc_hours"))
        as_h = _to_decimal(row.get("as_hours"))
        pp = _to_decimal(row.get("pp_hours"))
        pi = _to_decimal(row.get("pi_hours"))
        ap = _to_decimal(row.get("ap_hours"))
        sa = _to_decimal(row.get("sa_hours"))
        total = el + fc + as_h + pp + pi + ap + sa
        dur_raw = row.get("duration_days")
        dur_days = int(float(dur_raw)) if dur_raw not in (None, "") else None
        parsed.append({
            "module_order": int(float(row["module_order"])),
            "module_code": code,
            "module_name": str(row["module_name"]).strip(),
            "duration_days": dur_days,
            "el_hours": el,
            "fc_hours": fc,
            "as_hours": as_h,
            "pp_hours": pp,
            "pi_hours": pi,
            "ap_hours": ap,
            "sa_hours": sa,
            "total_hours": total,
        })
    return parsed


def parse_topics_rows(headers: list[str], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    required = {"module_code", "session_day", "session_type", "delivery_mode", "topic_details", "duration_hours"}
    missing = required - set(headers)
    if missing:
        raise ValueError(f"Topics import missing columns: {', '.join(sorted(missing))}")
    parsed: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        code = str(row.get("module_code") or "").strip()
        if not code:
            continue
        order_raw = row.get("session_order")
        parsed.append({
            "module_code": code,
            "session_order": int(float(order_raw)) if order_raw not in (None, "") else idx,
            "session_day": int(float(row["session_day"])),
            "session_code": str(row.get("session_code") or "").strip() or None,
            "session_type": norm(row["session_type"]),
            "delivery_mode": norm(row["delivery_mode"]),
            "topic_details": str(row["topic_details"]).strip(),
            "duration_hours": _to_decimal(row["duration_hours"]),
            "faculty_role": str(row.get("faculty_role") or "").strip() or None,
        })
    return parsed


def parse_holiday_rows(headers: list[str], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if "Date" not in headers:
        raise ValueError("Holidays file must contain a 'Date' column.")
    parsed: list[dict[str, Any]] = []
    for row in rows:
        raw_date = row.get("Date")
        if raw_date in (None, ""):
            continue
        hdate = parse_flexible_date(raw_date)
        name = str(row.get("Public Holiday") or "").strip() or None
        country = str(row.get("Country") or "SG").strip() or "SG"
        parsed.append({"holiday_date": hdate, "holiday_name": name, "country_code": country})
    return parsed


def parse_module_request_rows(headers: list[str], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    required = {"module_code", "soc_date"}
    missing = required - set(headers)
    if missing:
        raise ValueError(f"Module requests CSV missing columns: {', '.join(sorted(missing))}")
    parsed: list[dict[str, Any]] = []
    for row in rows:
        code = str(row.get("module_code") or "").strip()
        if not code:
            continue
        soc = parse_flexible_date(row["soc_date"])
        sched_type = str(row.get("schedule_type") or "Weekdays").strip()
        dur_raw = row.get("duration_in_days")
        dur_days = int(float(dur_raw)) if dur_raw not in (None, "") else 14
        parsed.append({
            "module_code": code,
            "soc_date": soc,
            "schedule_type": sched_type,
            "duration_days": dur_days,
        })
    return parsed
