"""CSV / Excel import service for Qualification Modules, Topics Master, Holidays, and Module Requests."""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from openpyxl import load_workbook

from app.services.scheduling_engine import as_hours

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


def _dedupe_headers(raw_headers: list[str]) -> list[str]:
    """Ensure duplicate column names (e.g. two 'Session Mode' cols) stay distinct."""
    counts: dict[str, int] = {}
    out: list[str] = []
    for h in raw_headers:
        clean = str(h).strip() if h is not None else ""
        if not clean:
            out.append("")
            continue
        counts[clean] = counts.get(clean, 0) + 1
        out.append(clean if counts[clean] == 1 else f"{clean} ({counts[clean]})")
    return out


def _clean_cell_text(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    if text.endswith("*"):
        text = text[:-1].strip()
    if text.upper().startswith("ERR:") or text.upper() in ("NA", "N/A", "#N/A", "#REF!", "#VALUE!"):
        return ""
    return text


def _extract_module_code_from_session_code(session_code: str) -> str:
    """Derive module_code from session_code like 'ADAP-FDAD-BPF-EL01' -> 'ADAP-FDAD-BPF'."""
    code = _clean_cell_text(session_code)
    if not code:
        return ""
    # Strip trailing -XX01 / -XXX01 session suffix (e.g. -EL01, -FC02, -SA01, -PM04, -OB01)
    stripped = re.sub(r"-[A-Za-z]{2,4}\d{1,3}$", "", code)
    return stripped if stripped != code else code


def _parse_int_clean(value: Any, fallback: int = 0) -> int:
    text = _clean_cell_text(value)
    if not text:
        return fallback
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        raise ValueError(f"Could not parse integer from {value!r}")
    return int(float(match.group(0)))


def _normalize_delivery_mode(value: Any, session_type: str = "") -> str:
    text = _clean_cell_text(value)
    upper = text.upper()
    if upper:
        if "ONLINE ASYNCHRONOUS" in upper:
            return "ASYNC"
        if "ONLINE SYNCHRONOUS" in upper:
            return "SYNC"
        if "ASYNC" in upper or "SYNC" in upper:
            return text[:40]
    # Infer from session_type if mode cell is missing or an error string
    st = session_type.upper()
    if st in ("EL", "PI", "AP", "OB"):
        return "ASYNC"
    return "SYNC"


def _read_rows_from_csv(raw_bytes: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    raw_headers = next(reader, None)
    if not raw_headers:
        return [], []
    headers = _dedupe_headers(raw_headers)
    rows: list[dict[str, Any]] = []
    for values in reader:
        if not any(v is not None and str(v).strip() != "" for v in values):
            continue
        row = {headers[i]: values[i] for i in range(min(len(headers), len(values))) if headers[i]}
        rows.append(row)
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
        headers = _dedupe_headers([str(h) if h is not None else "" for h in raw_headers])
        rows: list[dict[str, Any]] = []
        for values in iter_rows:
            if not any(v is not None and str(v).strip() != "" for v in values):
                continue
            row = {headers[i]: values[i] for i in range(min(len(headers), len(values))) if headers[i]}
            rows.append(row)
        return headers, rows
    finally:
        wb.close()


def list_excel_sheets(filename: str, raw_bytes: bytes) -> list[str]:
    if not filename.lower().endswith(".xlsx"):
        return []
    wb = load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def apply_column_mapping(
    rows: list[dict[str, Any]],
    mapping: dict[str, str | None],
) -> tuple[list[str], list[dict[str, Any]]]:
    """Remap rows from arbitrary user column headers to canonical target fields.

    mapping: { target_field: source_header_or_None }
    """
    active = {target: src for target, src in mapping.items() if src}
    headers = list(active.keys())
    remapped: list[dict[str, Any]] = []
    for row in rows:
        new_row = {target: row.get(src) for target, src in active.items()}
        remapped.append(new_row)
    return headers, remapped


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


def _auto_alias_topic_rows(headers: list[str], rows: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Auto-map common raw Topics Master Excel headers when canonical keys aren't already present."""
    lower_map: dict[str, str] = {}
    for h in headers:
        lk = str(h or "").strip().lower()
        if lk and lk not in lower_map:
            lower_map[lk] = h

    alias_map = {
        "module_code": ["module_code", "module code", "unit code", "unit_code", "module"],
        "session_day": ["session_day", "session day", "day no", "day_no", "day number", "day"],
        "session_order": ["session_order", "session order", "session id", "session no", "seq", "order", "no"],
        "session_code": ["session_code", "session code"],
        "session_type": ["session_type", "session type", "activity type", "type", "class type"],
        "delivery_mode": ["delivery_mode", "delivery mode", "session mode", "mode", "sync/async"],
        "topic_details": ["topic_details", "topic details", "session details", "topics", "topic", "details", "description"],
        "duration_hours": ["duration_hours", "duration hrs", "duration", "hours", "hrs"],
        "faculty_role": ["faculty_role", "faculty role", "faculty name", "faculty", "lecturer", "trainer"],
    }

    resolved: dict[str, str] = {}
    for canon, aliases in alias_map.items():
        if canon in headers:
            resolved[canon] = canon
            continue
        for a in aliases:
            if a in lower_map:
                resolved[canon] = lower_map[a]
                break

    if all(k == v for k, v in resolved.items()) and set(resolved.keys()).issubset(set(headers)):
        return headers, rows

    new_headers = list(headers)
    for canon in resolved:
        if canon not in new_headers:
            new_headers.append(canon)
    new_rows = []
    for row in rows:
        nr = dict(row)
        for canon, src in resolved.items():
            if canon not in nr or nr[canon] in (None, ""):
                nr[canon] = row.get(src)
        new_rows.append(nr)
    return new_headers, new_rows


def parse_topics_rows(headers: list[str], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    headers, rows = _auto_alias_topic_rows(headers, rows)
    header_set = set(headers)
    if "module_code" not in header_set and "session_code" not in header_set:
        raise ValueError("Topics import requires either 'module_code' or 'session_code' column.")
    required = {"session_day", "topic_details", "duration_hours"}
    missing = required - header_set
    if missing:
        raise ValueError(f"Topics import missing columns: {', '.join(sorted(missing))}")
    parsed: list[dict[str, Any]] = []
    per_mod_counter: dict[str, int] = {}
    for row in rows:
        sess_code = _clean_cell_text(row.get("session_code"))
        raw_mod_code = _clean_cell_text(row.get("module_code"))
        if raw_mod_code and re.search(r"-[A-Za-z]{2,4}\d{1,3}$", raw_mod_code):
            # Also strip session suffix if user/AI mapped module_code to the Session Code column
            if not sess_code:
                sess_code = raw_mod_code
            mod_code = _extract_module_code_from_session_code(raw_mod_code)
        else:
            mod_code = raw_mod_code
        if not mod_code and sess_code:
            mod_code = _extract_module_code_from_session_code(sess_code)
        if not mod_code:
            continue

        per_mod_counter[mod_code] = per_mod_counter.get(mod_code, 0) + 1
        order_raw = _clean_cell_text(row.get("session_order"))
        session_order = _parse_int_clean(order_raw, per_mod_counter[mod_code]) if order_raw else per_mod_counter[mod_code]

        raw_type = _clean_cell_text(row.get("session_type")).upper()
        if not raw_type and sess_code:
            m = re.search(r"-([A-Za-z]{2,3})\d{1,3}$", sess_code)
            raw_type = m.group(1).upper() if m else "FC"
        # Normalize legacy 'PM' (Project Mentoring) -> 'PP' to match Learning Design codes if desired? Keep exact upper code.
        delivery_mode = _normalize_delivery_mode(row.get("delivery_mode"), raw_type)

        topic_text = str(row.get("topic_details") or "").strip()
        if not topic_text:
            continue

        parsed.append({
            "module_code": mod_code,
            "session_order": session_order,
            "session_day": _parse_int_clean(row.get("session_day"), 1),
            "session_code": sess_code or None,
            "session_type": raw_type,
            "delivery_mode": delivery_mode,
            "topic_details": topic_text,
            "duration_hours": _to_decimal(row.get("duration_hours")),
            "faculty_role": _clean_cell_text(row.get("faculty_role")) or None,
        })
    return parsed


def detect_import_duplicates(import_type: str, items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (deduped_items, in_file_duplicates) for preview/import checks."""
    deduped: dict[tuple, dict[str, Any]] = {}
    dups: list[dict[str, Any]] = []
    for idx, rec in enumerate(items, start=1):
        if import_type == "modules":
            key = (str(rec.get("module_code") or "").upper(),)
            label = key[0]
            reason = "Duplicate module_code in file"
        elif import_type == "topics":
            mc = str(rec.get("module_code") or "").upper()
            sc = str(rec.get("session_code") or "").upper()
            if sc:
                key = (mc, sc)
                label = f"{mc} / {sc}"
                reason = "Duplicate session_code in file"
            else:
                key = (mc, int(rec.get("session_day") or 0), int(rec.get("session_order") or 0))
                label = f"{mc} / Day {key[1]} Ord {key[2]}"
                reason = "Duplicate (module_code, day, order) in file"
        elif import_type == "holidays":
            hd = rec["holiday_date"].isoformat() if hasattr(rec["holiday_date"], "isoformat") else str(rec["holiday_date"])
            cc = str(rec.get("country_code") or "SG").upper()
            key = (hd, cc)
            label = f"{hd} ({cc})"
            reason = "Duplicate date & country in file"
        elif import_type == "faculty":
            nm = str(rec.get("name") or "").strip().lower()
            key = (nm,)
            label = str(rec.get("name") or "")
            reason = "Duplicate faculty name in file"
        else:
            key = (idx,)
            label = str(idx)
            reason = "Duplicate"

        if key in deduped:
            dups.append({"row_index": idx, "key": label, "reason": reason})
            if import_type == "holidays" and not deduped[key].get("holiday_name") and rec.get("holiday_name"):
                deduped[key]["holiday_name"] = rec["holiday_name"]
        else:
            deduped[key] = rec
    return list(deduped.values()), dups


def parse_holiday_rows(
    headers: list[str],
    rows: list[dict[str, Any]],
    default_country: str = "SG",
    return_duplicates: bool = False,
):
    if "Date" not in headers:
        raise ValueError("Holidays file must contain a 'Date' column.")
    raw_items: list[dict[str, Any]] = []
    for row in rows:
        raw_date = row.get("Date")
        if raw_date in (None, ""):
            continue
        hdate = parse_flexible_date(raw_date)
        name = str(row.get("Public Holiday") or "").strip() or None
        country = str(row.get("Country") or default_country or "SG").strip().upper()[:10] or "SG"
        raw_items.append({"holiday_date": hdate, "holiday_name": name, "country_code": country})
    deduped, dups = detect_import_duplicates("holidays", raw_items)
    if return_duplicates:
        return raw_items, deduped, dups
    return deduped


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


def parse_faculty_rows(
    headers: list[str],
    rows: list[dict[str, Any]],
    return_duplicates: bool = False,
):
    """Parse faculty directory CSV/Excel rows accepting common header aliases."""
    lower_map = {str(h).strip().lower(): h for h in headers if h}

    def _find(*candidates: str) -> str | None:
        for cand in candidates:
            if cand in lower_map:
                return lower_map[cand]
        return None

    name_col = _find("name", "faculty name", "full name", "faculty_name", "lecturer", "lecturer name", "mentor", "staff name")
    if not name_col:
        raise ValueError("Faculty file must include a 'name' column (e.g. name, role, email, active).")
    role_col = _find("role", "faculty role", "faculty_role", "type", "position", "designation")
    email_col = _find("email", "email address", "email_address", "mail")
    active_col = _find("active", "status", "is_active")

    raw_items: list[dict[str, Any]] = []
    for row in rows:
        name = _clean_cell_text(row.get(name_col))
        if not name:
            continue
        role = _clean_cell_text(row.get(role_col)) if role_col else ""
        if not role:
            role = "Lecturer"
        email = _clean_cell_text(row.get(email_col)) if email_col else ""
        active = True
        if active_col:
            raw_act = _clean_cell_text(row.get(active_col)).lower()
            if raw_act in ("false", "0", "no", "n", "inactive", "disabled"):
                active = False
        raw_items.append({
            "name": name,
            "role": role,
            "email": email or None,
            "active": active,
        })

    if not raw_items:
        raise ValueError("No valid faculty rows found (every row had an empty name).")
    deduped, dups = detect_import_duplicates("faculty", raw_items)
    if return_duplicates:
        return raw_items, deduped, dups
    return deduped
