"""Groq API smart CSV/Excel column mapping & NLP import validation service.

- If uploaded headers already match the canonical template exactly (and no NLP query
  is provided), validation succeeds immediately without calling the LLM.
- Otherwise, calls Groq Chat Completions (JSON mode) to infer a {target_field: source_header}
  mapping, validate required fields, and explain any gaps or warnings.
- Falls back cleanly to deterministic alias matching if GROQ_API_KEY is not configured.
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.core.config import settings

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

IMPORT_SCHEMAS: dict[str, dict[str, Any]] = {
    "modules": {
        "required": ["module_order", "module_code", "module_name"],
        "optional": [
            "duration_days", "el_hours", "fc_hours", "as_hours",
            "pp_hours", "pi_hours", "ap_hours", "sa_hours",
        ],
        "descriptions": {
            "module_order": "Sequence number of the module (e.g. 1, 2, 3 or Sl No / M1)",
            "module_code": "Unique module/unit code (e.g. PDWD-FED, Unit Code)",
            "module_name": "Full title/name of the module",
            "duration_days": "Calendar duration in days for the module",
            "el_hours": "E-Learning (Async) hours",
            "fc_hours": "Flipped Class (Sync) hours",
            "as_hours": "MS-Assignments (Sync) hours",
            "pp_hours": "MS-Project Mentoring (Sync) hours",
            "pi_hours": "MS-Project Implementation (Async) hours",
            "ap_hours": "MS-Additional Practice (Async) hours",
            "sa_hours": "Assessment (Sync) hours",
        },
        "aliases": {
            "module_order": ["module_order", "order", "sl no", "sl_no", "s/n", "no", "seq", "sequence"],
            "module_code": ["module_code", "module code", "unit code", "unit_code", "code"],
            "module_name": ["module_name", "module name", "module names", "unit name", "unit_name", "name", "title"],
            "duration_days": ["duration_days", "duration days", "days", "module duration"],
            "el_hours": ["el_hours", "e-learning (async)", "e-learning", "el", "elearning"],
            "fc_hours": ["fc_hours", "flipped class (sync)", "flipped class", "fc"],
            "as_hours": ["as_hours", "ms-assignments (sync)", "assignment", "assignments", "as"],
            "pp_hours": ["pp_hours", "ms – project mentoring (sync)", "ms-project mentoring", "project mentoring", "pp", "pm"],
            "pi_hours": ["pi_hours", "ms-project implementation (async)", "project implementation", "pi"],
            "ap_hours": ["ap_hours", "ms-additional practice (async)", "additional practice", "ap"],
            "sa_hours": ["sa_hours", "assessment (sync)", "assessment", "sa"],
        },
    },
    "topics": {
        "required": ["session_day", "session_type", "delivery_mode", "topic_details", "duration_hours"],
        "optional": ["module_code", "session_code", "session_order", "faculty_role"],
        "descriptions": {
            "module_code": "Module/unit code (optional if session_code embeds it, e.g. ADAP-FDAD-BPF-EL01)",
            "session_day": "Relative session day number (e.g. 1, 2, 3...)",
            "session_type": "Session type code: EL, FC, AS, PP/PM, PI, AP, SA, or OB",
            "delivery_mode": "Exact Session Mode label shown in schedules (e.g. KN-Async, KN-Sync, SK-Async, MS-Sync (M), EL-Async, FC-Sync, MS-Sync). Prefer the first 'Session Mode' column containing hyphenated Sync/Async labels over duplicate columns.",
            "topic_details": "Topic description / Topics / session title",
            "duration_hours": "Duration of the session (e.g. 3 or 30 Min)",
            "session_order": "Order of session (e.g. Session ID or row order if absent)",
            "session_code": "Unique session code (e.g. ADAP-FDAD-BPF-EL01 — module_code is auto-extracted from this!)",
            "faculty_role": "Faculty name or role (optional; Err:507/NA are cleaned automatically)",
        },
        "aliases": {
            "module_code": ["module_code", "module code", "unit code", "unit_code", "module"],
            "session_day": ["session_day", "session day", "day no", "day_no", "day number", "day"],
            "session_type": ["session_type", "session type", "activity type", "type", "class type"],
            "delivery_mode": ["delivery_mode", "delivery mode", "session mode", "mode", "sync/async"],
            "topic_details": ["topic_details", "topic details", "session details", "topics", "topic", "details", "description"],
            "duration_hours": ["duration_hours", "duration hrs", "duration", "hours", "hrs"],
            "session_order": ["session_order", "session order", "session id", "session no", "seq", "order", "no"],
            "session_code": ["session_code", "session code"],
            "faculty_role": ["faculty_role", "faculty role", "faculty name", "faculty", "lecturer", "trainer"],
        },
    },
    "holidays": {
        "required": ["Date"],
        "optional": ["Public Holiday", "Country"],
        "descriptions": {
            "Date": "Holiday date (YYYY-MM-DD, DD-MMM-YY, DD/MM/YYYY, etc.)",
            "Public Holiday": "Official name or description of the public holiday",
            "Country": "Country code or name (e.g. SG, MY, MM, IN, PH)",
        },
        "aliases": {
            "Date": ["date", "holiday date", "holiday_date", "dt"],
            "Public Holiday": ["public holiday", "holiday name", "holiday_name", "holiday", "name", "occasion", "event", "description", "festival", "observance"],
            "Country": ["country", "country_code", "country code", "region", "location"],
        },
    },
}


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").strip().lower()).strip()


def _fallback_map(source_headers: list[str], schema: dict[str, Any]) -> dict[str, str | None]:
    norm_headers = {_norm_key(h): h for h in source_headers if h}
    all_fields = schema["required"] + schema["optional"]
    mapping: dict[str, str | None] = {}
    for field in all_fields:
        matched = None
        for alias in schema["aliases"].get(field, [field]):
            nk = _norm_key(alias)
            if nk in norm_headers:
                matched = norm_headers[nk]
                break
        if matched is None:
            for nh, orig in norm_headers.items():
                if _norm_key(field) in nh or any(_norm_key(a) in nh for a in schema["aliases"].get(field, []) if len(a) >= 4):
                    matched = orig
                    break
        mapping[field] = matched
    return mapping


def _call_groq_for_mapping(
    import_type: str,
    schema: dict[str, Any],
    source_headers: list[str],
    sample_rows: list[dict[str, Any]],
    sheet_names: list[str],
    selected_sheet: str | None,
    user_query: str | None,
) -> dict[str, Any]:
    system_prompt = (
        "You are a strict data-engineering assistant that maps arbitrary CSV/Excel column headers "
        "to a target scheduling schema. Respond ONLY with valid JSON matching this exact structure:\n"
        '{"mapping": {<target_field>: <exact_source_header_or_null>}, '
        '"recommended_sheet": <sheet_name_or_null>, '
        '"notes": "<concise explanation of mappings, issues, or answers to user instructions>", '
        '"warnings": ["<optional warning>"]}\n'
        "Rules:\n"
        "- Only use exact column names from source_headers, or null if not present.\n"
        "- Never invent column names.\n"
        "- Follow any explicit user_query instructions when choosing mappings."
    )
    user_payload = {
        "import_type": import_type,
        "required_fields": schema["required"],
        "optional_fields": schema["optional"],
        "field_descriptions": schema["descriptions"],
        "source_headers": source_headers,
        "sample_rows": sample_rows[:3],
        "sheet_names": sheet_names,
        "selected_sheet": selected_sheet,
        "user_query": (user_query or "").strip() or None,
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": settings.groq_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, default=str)},
        ],
    }
    with httpx.Client(timeout=25.0) as client:
        resp = client.post(GROQ_API_URL, headers=headers, json=body)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def analyze_import_columns(
    import_type: str,
    source_headers: list[str],
    sample_rows: list[dict[str, Any]],
    sheet_names: list[str] | None = None,
    selected_sheet: str | None = None,
    user_query: str | None = None,
) -> dict[str, Any]:
    """Validate and map uploaded CSV/Excel headers to the canonical schema."""
    if import_type not in IMPORT_SCHEMAS:
        raise ValueError(f"Unsupported import_type '{import_type}'. Use 'modules', 'topics', or 'holidays'.")

    schema = IMPORT_SCHEMAS[import_type]
    required = schema["required"]
    all_fields = required + schema["optional"]
    sheet_names = sheet_names or []
    header_set = set(source_headers)

    exact_match = all(f in header_set for f in required) and not (user_query or "").strip()
    if exact_match:
        mapping = {f: (f if f in header_set else None) for f in all_fields}
        return {
            "exact_match": True,
            "provider": "exact",
            "model": None,
            "required_fields": required,
            "optional_fields": schema["optional"],
            "mapping": mapping,
            "missing_required": [],
            "recommended_sheet": selected_sheet,
            "notes": "All required template columns match exactly. Ready to import directly.",
            "warnings": [],
        }

    warnings: list[str] = []
    recommended_sheet = selected_sheet
    notes = ""
    provider = "fallback"
    model_used: str | None = None

    if settings.groq_api_key:
        try:
            ai = _call_groq_for_mapping(
                import_type=import_type,
                schema=schema,
                source_headers=source_headers,
                sample_rows=sample_rows,
                sheet_names=sheet_names,
                selected_sheet=selected_sheet,
                user_query=user_query,
            )
            raw_map = ai.get("mapping") or {}
            # Whitelist only valid target fields and exact existing source headers
            mapping = {
                f: (raw_map.get(f) if raw_map.get(f) in header_set else None)
                for f in all_fields
            }
            rec_sheet = ai.get("recommended_sheet")
            if rec_sheet and rec_sheet in sheet_names:
                recommended_sheet = rec_sheet
            notes = str(ai.get("notes") or "Groq AI mapped your columns automatically.")
            warnings = [str(w) for w in (ai.get("warnings") or [])]
            provider = "groq"
            model_used = settings.groq_model
        except Exception as exc:
            mapping = _fallback_map(source_headers, schema)
            notes = f"Groq API call failed ({exc}); applied local fuzzy column matching instead."
            warnings = ["Review the mapped columns carefully before importing."]
    else:
        mapping = _fallback_map(source_headers, schema)
        notes = (
            "GROQ_API_KEY is not configured yet — applied local smart alias matching. "
            "Add GROQ_API_KEY in .env to enable full Groq AI validation and NLP query understanding."
        )
        warnings = ["GROQ_API_KEY not set (using fallback alias matching)."]

    missing_required = [f for f in required if not mapping.get(f)]
    # For topics, either module_code OR session_code is acceptable (module_code is auto-derived from session_code)
    if import_type == "topics" and not mapping.get("module_code") and not mapping.get("session_code"):
        missing_required.append("module_code or session_code")
    elif import_type == "topics" and not mapping.get("module_code") and mapping.get("session_code"):
        warnings.append(
            f"module_code is not in the sheet — it will be auto-extracted from '{mapping['session_code']}' "
            "(e.g. ADAP-FDAD-BPF-EL01 → ADAP-FDAD-BPF)."
        )
    if import_type == "topics" and not mapping.get("session_order"):
        warnings.append("session_order is not mapped — row order within each module will be used automatically.")
    return {
        "exact_match": False,
        "provider": provider,
        "model": model_used,
        "required_fields": required,
        "optional_fields": schema["optional"],
        "mapping": mapping,
        "missing_required": missing_required,
        "recommended_sheet": recommended_sheet,
        "notes": notes,
        "warnings": warnings,
    }


def fetch_holidays_with_groq(country: str, year: int) -> dict[str, Any]:
    """Ask Groq AI for official public holidays for a given country & year."""
    if not settings.groq_api_key:
        raise ValueError("GROQ_API_KEY is not configured in .env.")
    country_clean = str(country or "").strip()
    if not country_clean:
        raise ValueError("Country is required.")
    if not (2000 <= int(year) <= 2100):
        raise ValueError("Year must be between 2000 and 2100.")

    system_prompt = (
        "You are a precise calendar assistant. Return the official nationwide public holidays "
        "for the requested country and calendar year as strict JSON matching:\n"
        '{"country_code": "<2-letter ISO code>", "year": <int>, '
        '"holidays": [{"date": "YYYY-MM-DD", "name": "<official holiday name>"}], '
        '"notes": "<short note if any lunar/observed dates are approximate>"}\n'
        "Rules:\n"
        "- Include every nationwide statutory public holiday for that year.\n"
        "- Use exact ISO date format YYYY-MM-DD.\n"
        "- Sort chronologically by date.\n"
        "- Do not include unofficial observances."
    )
    user_payload = json.dumps({"country": country_clean, "year": int(year)})
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": settings.groq_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(GROQ_API_URL, headers=headers, json=body)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    iso_code = str(data.get("country_code") or country_clean[:2]).strip().upper()[:10]
    cleaned: list[dict[str, str]] = []
    for item in data.get("holidays") or []:
        dt = str(item.get("date") or "").strip()
        nm = str(item.get("name") or "").strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}$", dt) and nm:
            cleaned.append({"date": dt, "name": nm, "country_code": iso_code})
    return {
        "country_code": iso_code,
        "year": int(year),
        "model": settings.groq_model,
        "holidays": cleaned,
        "notes": str(data.get("notes") or "Please verify lunar/observed holiday dates before saving."),
    }
