
from __future__ import annotations

import csv
import argparse
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from xml.etree import ElementTree as ET

from collections import defaultdict
from copy import copy
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.utils.datetime import from_excel, to_excel


# ============================================================
# 1. CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

TEMPLATE_DIR = BASE_DIR / "templates" / "modules"
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"

EXCEL_DIR = OUTPUT_DIR / "Excel"
PDF_DIR = OUTPUT_DIR / "PDF"
SMS_DIR = OUTPUT_DIR / "SMS"
REPORT_DIR = OUTPUT_DIR / "Reports"

SOC_FILE = INPUT_DIR / "module_soc_requests.csv"
SMS_TEMPLATE = BASE_DIR/ "templates" / "SMS_Import Template.xlsx"

LIBREOFFICE = (
    shutil.which("libreoffice")
    or shutil.which("soffice")
    or next(
        (
            str(path)
            for path in (
                Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
                Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
            )
            if path.exists()
        ),
        None
    )
)

# Template-specific columns
MODULE_CODE_CELL = "H6"

SESSION_HEADER_ROW_DEFAULT = 17
SESSION_DATE_COL = 6       # F
SESSION_DAY_COL = 7        # G
SESSION_TYPE_COL = 2       # B
SESSION_DETAILS_COL = 3    # C
START_TIME_COL = 13        # M
END_TIME_COL = 14          # N

SMS_SOURCE_START_COL = 9   # I onwards

SMS_HEADER_ROW = 1
SMS_DATA_START_ROW = 2

DATE_FORMAT = "dd-mmm-yy"

# Do not silently assign a classification to mixed schedules.
ASK_FOR_MIXED_CLASSIFICATION = True


# ============================================================
# 2. INITIALISE DIRECTORIES
# ============================================================

for folder in [
    EXCEL_DIR,
    PDF_DIR,
    SMS_DIR,
    REPORT_DIR
]:
    folder.mkdir(parents=True, exist_ok=True)


# ============================================================
# 3. GENERAL UTILITIES
# ============================================================

def normalise(value):
    """Normalise column titles for matching."""

    if value is None:
        return ""

    return re.sub(
        r"[^a-z0-9]",
        "",
        str(value).strip().lower()
    )


def safe_module_code(value):
    """Prevent invalid filename characters."""

    return re.sub(
        r'[<>:"/\\|?*]',
        "_",
        str(value).strip()
    )


def normalise_calculated_date(value):
    """Convert Excel serial values returned by data-only loading."""

    if isinstance(value, (datetime, date)):
        return value

    if isinstance(value, (int, float)):
        converted = from_excel(value)
        if isinstance(converted, datetime):
            return converted
        if isinstance(converted, date):
            return datetime.combine(converted, time.min)

    return value


def parse_soc_date(value):
    """Accept ISO dates and common date formats."""

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    text = str(value).strip()

    for date_format in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d-%B-%Y",
    ):
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            continue

    raise ValueError(
        f"Invalid SOC date: {value}. "
        "Use YYYY-MM-DD or DD-MMM-YYYY."
    )


def get_module_code(ws):

    value = ws[MODULE_CODE_CELL].value

    if not value or str(value).startswith("="):
        raise ValueError(
            f"Module code unavailable in {MODULE_CODE_CELL}"
        )

    return str(value).strip().upper()


def module_code_matches(value, module_code):
    if value is None:
        return False

    template_code = str(value).strip().upper()
    requested_code = str(module_code).strip().upper()

    return (
        template_code == requested_code
        or (
            requested_code.startswith("CLAS-")
            and template_code == requested_code[len("CLAS-"):]
        )
    )


def preserve_excel_header_footer(template_file, staging_file):
    """Restore Excel header/footer VML image parts removed by openpyxl."""

    spreadsheet_ns = (
        "http://schemas.openxmlformats.org/"
        "spreadsheetml/2006/main"
    )
    office_rel_ns = (
        "http://schemas.openxmlformats.org/"
        "officeDocument/2006/relationships"
    )
    package_rel_ns = (
        "http://schemas.openxmlformats.org/"
        "package/2006/relationships"
    )
    content_types_ns = (
        "http://schemas.openxmlformats.org/"
        "package/2006/content-types"
    )

    ET.register_namespace("", spreadsheet_ns)
    ET.register_namespace("r", office_rel_ns)

    def worksheet_parts(archive):
        workbook = ET.fromstring(
            archive.read("xl/workbook.xml")
        )
        rels = ET.fromstring(
            archive.read("xl/_rels/workbook.xml.rels")
        )

        workbook_rel_targets = {
            rel.attrib["Id"]: rel.attrib["Target"].lstrip("/")
            for rel in rels
            if rel.attrib.get("Type", "").endswith("/worksheet")
        }

        for sheet in workbook.find(
            f"{{{spreadsheet_ns}}}sheets"
        ):
            name = sheet.attrib.get("name")
            if name:
                rid = sheet.attrib.get(f"{{{office_rel_ns}}}id")
                target = workbook_rel_targets.get(rid)
                if target:
                    if not target.startswith("xl/"):
                        target = f"xl/{target}"
                    if name == staging_file.name:
                        return target

        for sheet in workbook.find(
            f"{{{spreadsheet_ns}}}sheets"
        ):
            rid = sheet.attrib.get(f"{{{office_rel_ns}}}id")
            target = workbook_rel_targets.get(rid)
            if target:
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                return target

        raise ValueError("Worksheet part not found.")

    with zipfile.ZipFile(template_file, "r") as template_zip:
        with zipfile.ZipFile(staging_file, "r") as staging_zip:
            template_worksheet = worksheet_parts(template_zip)
            staging_worksheet = worksheet_parts(staging_zip)

            template_sheet_rel = (
                str(Path(template_worksheet).parent / "_rels")
                + "/"
                + Path(template_worksheet).name
                + ".rels"
            ).replace("\\", "/")
            staging_sheet_rel = (
                str(Path(staging_worksheet).parent / "_rels")
                + "/"
                + Path(staging_worksheet).name
                + ".rels"
            ).replace("\\", "/")

            template_names = set(template_zip.namelist())
            staged_names = set(staging_zip.namelist())

            replacement_parts = {}

            for name in (
                "xl/drawings/vmlDrawing1.vml",
                "xl/drawings/_rels/vmlDrawing1.vml.rels",
                "xl/media/image1.png",
                "xl/media/image2.png",
            ):
                if name in template_names:
                    replacement_parts[name] = template_zip.read(name)

            template_sheet_xml = ET.fromstring(
                template_zip.read(template_worksheet)
            )
            staging_sheet_xml = ET.fromstring(
                staging_zip.read(staging_worksheet)
            )

            template_header_footer = template_sheet_xml.find(
                f"{{{spreadsheet_ns}}}headerFooter"
            )
            if template_header_footer is not None:
                old_header_footer = staging_sheet_xml.find(
                    f"{{{spreadsheet_ns}}}headerFooter"
                )
                if old_header_footer is not None:
                    staging_sheet_xml.remove(old_header_footer)

                staging_sheet_xml.append(
                    ET.fromstring(ET.tostring(template_header_footer))
                )

            template_legacy = template_sheet_xml.find(
                f"{{{spreadsheet_ns}}}legacyDrawingHF"
            )
            if template_legacy is not None:
                old_legacy = staging_sheet_xml.find(
                    f"{{{spreadsheet_ns}}}legacyDrawingHF"
                )
                if old_legacy is not None:
                    staging_sheet_xml.remove(old_legacy)
                staging_sheet_xml.append(
                    ET.fromstring(ET.tostring(template_legacy))
                )

            replacement_parts[staging_worksheet] = ET.tostring(
                staging_sheet_xml,
                encoding="utf-8",
                xml_declaration=True
            )

            try:
                staging_sheet_rel_xml = ET.fromstring(
                    staging_zip.read(staging_sheet_rel)
                )
            except KeyError:
                staging_sheet_rel_xml = ET.Element(
                    f"{{{package_rel_ns}}}Relationships"
                )

            used_ids = {
                rel.attrib["Id"]
                for rel in staging_sheet_rel_xml
                if "Id" in rel.attrib
            }
            next_id = 1

            def unused_relationship_id():
                nonlocal next_id
                while f"rId{next_id}" in used_ids:
                    next_id += 1
                rid = f"rId{next_id}"
                used_ids.add(rid)
                next_id += 1
                return rid

            vml_relationship = None
            for rel in staging_sheet_rel_xml:
                if rel.attrib.get("Type", "").endswith("/vmlDrawing"):
                    vml_relationship = rel
                    break

            if vml_relationship is None:
                vml_relationship = ET.SubElement(
                    staging_sheet_rel_xml,
                    f"{{{package_rel_ns}}}Relationship"
                )
                legacy_relationship_id = (
                    template_legacy.attrib.get(
                        f"{{{office_rel_ns}}}id"
                    )
                    if template_legacy is not None
                    else None
                )
                vml_relationship.set(
                    "Id",
                    legacy_relationship_id
                    or unused_relationship_id()
                )
                vml_relationship.set(
                    "Type",
                    "http://schemas.openxmlformats.org/"
                    "officeDocument/2006/relationships/vmlDrawing"
                )
                vml_relationship.set(
                    "Target",
                    "../drawings/vmlDrawing1.vml"
                )

            replacement_parts[staging_sheet_rel] = ET.tostring(
                staging_sheet_rel_xml,
                encoding="utf-8",
                xml_declaration=True
            )

            try:
                content_types = ET.fromstring(
                    staging_zip.read("[Content_Types].xml")
                )
                changed = False
                existing_defaults = {
                    item.attrib.get("Extension")
                    for item in content_types
                    if item.tag.endswith("Default")
                }
                if "png" not in existing_defaults:
                    ET.SubElement(
                        content_types,
                        f"{{{content_types_ns}}}Default",
                        {"Extension": "png", "ContentType": "image/png"}
                    )
                    changed = True
                if "vml" not in existing_defaults:
                    ET.SubElement(
                        content_types,
                        f"{{{content_types_ns}}}Default",
                        {
                            "Extension": "vml",
                            "ContentType":
                                "application/vnd.openxmlformats-"
                                "officedocument.vmlDrawing"
                        }
                    )
                    changed = True
                if changed:
                    replacement_parts["[Content_Types].xml"] = ET.tostring(
                        content_types,
                        encoding="utf-8",
                        xml_declaration=True
                    )
            except KeyError:
                pass

    temp_file = staging_file.with_name(
        staging_file.name + ".image-preserved.tmp"
    )

    with zipfile.ZipFile(staging_file, "r") as source_zip:
        with zipfile.ZipFile(
            temp_file,
            "w",
            zipfile.ZIP_DEFLATED
        ) as target_zip:
            for item in source_zip.infolist():
                if item.filename not in replacement_parts:
                    target_zip.writestr(item, source_zip.read(item.filename))

            for name, data in replacement_parts.items():
                target_zip.writestr(name, data)

    staging_file.unlink()
    temp_file.replace(staging_file)


# ============================================================
# 4. MATCH MODULE CODE TO EXCEL TEMPLATE
# ============================================================

def find_module_template(module_code):

    matches = []

    for file in TEMPLATE_DIR.glob("*.xlsx"):

        if file.name.lower().startswith("sms"):
            continue

        try:

            wb = load_workbook(
                file,
                read_only=True,
                data_only=False
            )

            for ws in wb.worksheets:

                value = ws[MODULE_CODE_CELL].value

                if module_code_matches(value, module_code):
                    matches.append(file)
                    break

            wb.close()

        except Exception as exc:
            print(f"Skipping {file.name}: {exc}")

    if len(matches) == 0:
        raise FileNotFoundError(
            f"No template found for {module_code}"
        )

    if len(matches) > 1:
        raise ValueError(
            f"Multiple templates found for {module_code}: "
            f"{matches}"
        )

    return matches[0]


# ============================================================
# 5. IDENTIFY SESSION ROWS
# ============================================================

def identify_session_structure(ws):

    header_row = None

    for row in range(1, ws.max_row + 1):

        values = [
            normalise(ws.cell(row, col).value)
            for col in range(1, ws.max_column + 1)
        ]

        if (
            "sessiontypemode" in values
            and "sessiondetails" in values
        ):
            header_row = row
            break

    if header_row is None:
        header_row = SESSION_HEADER_ROW_DEFAULT

    first_data_row = header_row + 1

    rows = []

    for row in range(first_data_row, ws.max_row + 1):

        session_type = ws.cell(
            row,
            SESSION_TYPE_COL
        ).value

        if session_type is not None:
            rows.append(row)

    if not rows:
        raise ValueError("No session records found.")

    return header_row, rows


# ============================================================
# 6. PRESERVE FORMULAS AND CREATE SCHEDULE WORKBOOK
# ============================================================

def formula_snapshot(ws):

    return {
        cell.coordinate: cell.value
        for row in ws.iter_rows()
        for cell in row
        if (
            isinstance(cell.value, str)
            and cell.value.startswith("=")
        )
    }


def create_schedule_workbook(
    template_file,
    module_code,
    soc_date,
    staging_file
):

    wb = load_workbook(template_file)
    try:
        ws = next(
            (
                sheet
                for sheet in wb.worksheets
                if module_code_matches(
                    sheet[MODULE_CODE_CELL].value,
                    module_code
                )
            ),
            None
        )

        if ws is None:
            raise ValueError("Matching worksheet not found.")

        sheet_name = ws.title
        original_formulas = formula_snapshot(ws)
        original_print_area = str(ws.print_area)
        workbook_epoch = wb.epoch
        header_row, session_rows = identify_session_structure(ws)
        first_session_row = session_rows[0]
    finally:
        wb.close()

    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError(
            "Microsoft Excel and pywin32 are required to edit "
            "the supplied workbook templates without losing "
            "their formatting and header/footer images."
        ) from exc

    staging_file.parent.mkdir(parents=True, exist_ok=True)
    excel = None
    template_wb = None

    try:
        pythoncom.CoInitialize()
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        template_wb = excel.Workbooks.Open(
            str(template_file.resolve()),
            UpdateLinks=0
        )
        excel.Calculation = -4105
        schedule_ws = template_wb.Worksheets(sheet_name)
        schedule_ws.Cells(
            first_session_row,
            SESSION_DATE_COL
        ).Value = to_excel(
            datetime.combine(soc_date, time.min),
            workbook_epoch
        )
        schedule_ws.Activate()
        template_wb.Application.CalculateFull()
        template_wb.SaveAs(
            str(staging_file.resolve()),
            FileFormat=51
        )
        template_wb.Close(SaveChanges=False)
        template_wb = None
        excel.Quit()
        excel = None
    except Exception as exc:
        raise RuntimeError(
            f"Could not create schedule workbook with Excel: {exc}"
        ) from exc
    finally:
        if template_wb is not None:
            try:
                template_wb.Close(SaveChanges=False)
            except Exception:
                pass
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()

    # Verify formulas, print area, and header/footer images survive.
    check_wb = load_workbook(staging_file, data_only=False)
    try:
        check_ws = check_wb[sheet_name]

        if formula_snapshot(check_ws) != original_formulas:
            raise ValueError(
                "Formula preservation check failed."
            )

        if str(check_ws.print_area) != original_print_area:
            raise ValueError(
                "Print area changed unexpectedly."
            )
    finally:
        check_wb.close()

    return session_rows, header_row, sheet_name


# ============================================================
# 7. RECALCULATE FORMULAS USING LIBREOFFICE
# ============================================================

def recalculate_workbook(workbook_file, temp_dir):
    temp_dir.mkdir(parents=True, exist_ok=True)

    if LIBREOFFICE:
        return recalculate_with_libreoffice(
            workbook_file,
            temp_dir
        )

    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError(
            "Formula recalculation requires LibreOffice or "
            "Microsoft Excel with pywin32 installed."
        ) from exc

    excel = None
    workbook = None
    calculated_file = temp_dir / workbook_file.name

    try:
        pythoncom.CoInitialize()
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        workbook = excel.Workbooks.Open(str(workbook_file.resolve()))
        workbook.Application.CalculateFullRebuild()
        workbook.SaveAs(
            str(calculated_file.resolve()),
            FileFormat=51
        )
        workbook.Close(SaveChanges=False)
        excel.Quit()
        workbook = None
        excel = None
    except Exception as exc:
        raise RuntimeError(
            f"Excel formula recalculation failed: {exc}"
        ) from exc
    finally:
        if workbook is not None:
            try:
                workbook.Close(SaveChanges=False)
            except Exception:
                pass
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()

    if not calculated_file.exists():
        raise RuntimeError(
            "Excel formula recalculation did not create "
            f"{calculated_file.name}"
        )

    return calculated_file


def recalculate_with_libreoffice(workbook_file, temp_dir):
    profile = temp_dir / f"profile_{uuid.uuid4().hex}"

    command = [
        LIBREOFFICE,
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless",
        "--convert-to",
        "xlsx",
        "--outdir",
        str(temp_dir),
        str(workbook_file)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=180
    )

    calculated_file = temp_dir / workbook_file.name

    if result.returncode != 0 or not calculated_file.exists():
        raise RuntimeError(
            f"Excel recalculation failed:\n{result.stderr}"
        )

    return calculated_file


# ============================================================
# 8. READ CALCULATED VALUES
# ============================================================

def read_calculated_schedule(calculated_file):

    wb = load_workbook(
        calculated_file,
        data_only=True
    )

    ws = wb.active

    header_row, session_rows = identify_session_structure(ws)

    records = []

    for row in session_rows:

        records.append({
            "row": row,
            "session_type": ws.cell(row, 2).value,
            "details": ws.cell(row, 3).value,
            "date": normalise_calculated_date(
                ws.cell(row, 6).value
            ),
            "day": ws.cell(row, 7).value,
            "start": ws.cell(row, 13).value,
            "end": ws.cell(row, 14).value,
        })

    wb.close()

    return records


# ============================================================
# 9. WEEKDAY / WEEKEND CLASSIFICATION
# ============================================================

def classify_schedule(records):

    # First session is explicitly excluded.
    remaining = records[1:]

    if not remaining:
        raise ValueError(
            "Cannot classify a schedule with no sessions "
            "after the first session."
        )

    weekdays = [
        r["date"].weekday()
        for r in remaining
        if isinstance(r["date"], (datetime, date))
    ]

    if len(weekdays) != len(remaining):
        raise ValueError(
            "Missing or invalid session dates."
        )

    is_weekend = [day >= 5 for day in weekdays]

    if all(is_weekend):
        return "Weekends"

    if not any(is_weekend):
        return "Weekdays"

    print(
        "\nMIXED SCHEDULE DETECTED.\n"
        "Sessions after the first include both "
        "weekdays and weekends."
    )

    if ASK_FOR_MIXED_CLASSIFICATION:

        answer = input(
            "Confirm filename classification "
            "(Weekdays / Weekends), or press Enter to skip: "
        ).strip()

        if answer in ("Weekdays", "Weekends"):
            return answer

    raise ValueError(
        "Mixed schedule requires user confirmation. "
        "No output files generated."
    )


def normalise_schedule_type(value):
    """Validate a schedule type supplied by the SOC input."""

    if not isinstance(value, str):
        raise ValueError(
            "schedule_type must be Weekdays or Weekends."
        )

    schedule_type = value.strip().casefold()
    if schedule_type == "weekdays":
        return "Weekdays"
    if schedule_type == "weekends":
        return "Weekends"

    raise ValueError(
        f"Invalid schedule_type {value!r}. "
        "Expected Weekdays or Weekends."
    )


# ============================================================
# 10. TIME CONVERSION AND VALIDATION
# ============================================================

def time_to_minutes(value):

    if value is None:
        return None

    if isinstance(value, datetime):
        return value.hour * 60 + value.minute

    if isinstance(value, time):
        return value.hour * 60 + value.minute

    if isinstance(value, (int, float)):
        if isinstance(value, float) and 0 <= value < 1:
            total_minutes = round(value * 24 * 60)
            if 0 <= total_minutes <= 24 * 60:
                return total_minutes

        if isinstance(value, float) and not value.is_integer():
            raise ValueError(f"Invalid time: {value}")

        hhmm = int(value)

        hours = hhmm // 100
        minutes = hhmm % 100

        if hours > 23 or minutes > 59:
            raise ValueError(f"Invalid time: {value}")

        return hours * 60 + minutes

    text = str(value).strip()

    match = re.search(
        r"(\d{1,2}):(\d{2})",
        text
    )

    if match:
        return (
            int(match.group(1)) * 60
            + int(match.group(2))
        )

    return None


def is_final_assessment(record):

    session_type = str(
        record["session_type"] or ""
    ).upper()

    details = str(
        record["details"] or ""
    ).upper()

    return (
        re.search(r"\bSA\b", session_type) is not None
        or "SUMMATIVE ASSESSMENT" in details
    )


def validate_schedule(records):

    issues = []
    conflicts = set()

    # Date sequence validation.
    previous_date = None

    for record in records:

        current = record["date"]

        if not isinstance(current, (datetime, date)):
            issues.append(
                f"Row {record['row']}: Invalid/missing date."
            )
            continue

        current_date = (
            current.date()
            if isinstance(current, datetime)
            else current
        )

        if (
            previous_date is not None
            and current_date < previous_date
        ):
            issues.append(
                f"Row {record['row']}: "
                "Date sequence is out of order."
            )

        previous_date = current_date

    # Time sequence validation.
    for record in records:

        try:
            start = time_to_minutes(record["start"])
            end = time_to_minutes(record["end"])

            if start is None or end is None:
                continue

            if end <= start:
                issues.append(
                    f"Row {record['row']}: "
                    "End time must be later than start time."
                )

        except ValueError as exc:
            issues.append(
                f"Row {record['row']}: {exc}"
            )

    # Overlap validation.
    for i, first in enumerate(records):

        for second in records[i + 1:]:

            if not isinstance(first["date"], (datetime, date)):
                continue

            if not isinstance(second["date"], (datetime, date)):
                continue

            d1 = first["date"].date() if isinstance(
                first["date"], datetime
            ) else first["date"]

            d2 = second["date"].date() if isinstance(
                second["date"], datetime
            ) else second["date"]

            if d1 != d2:
                continue

            s1 = time_to_minutes(first["start"])
            e1 = time_to_minutes(first["end"])
            s2 = time_to_minutes(second["start"])
            e2 = time_to_minutes(second["end"])

            if None in (s1, e1, s2, e2):
                continue

            overlap = s1 < e2 and s2 < e1

            if not overlap:
                continue

            # Only the designated final assessment
            # is exempt from overlap validation.

            if (
                is_final_assessment(first)
                or is_final_assessment(second)
            ):
                continue

            conflicts.add(first["row"])
            conflicts.add(second["row"])

            issues.append(
                f"Overlap: rows {first['row']} and "
                f"{second['row']} on {d1}."
            )

    return issues, conflicts


# ============================================================
# 11. GENERATE SMS IMPORT FILE
# ============================================================

def copy_row_style(ws, source_row, target_row):

    for col in range(1, ws.max_column + 1):

        source = ws.cell(source_row, col)
        target = ws.cell(target_row, col)

        if isinstance(target, MergedCell):
            continue

        if source.has_style:
            target._style = copy(source._style)

        if source.number_format:
            target.number_format = source.number_format

        if source.alignment:
            target.alignment = copy(source.alignment)

        if source.protection:
            target.protection = copy(source.protection)


def create_sms_import(
    calculated_file,
    sms_template,
    output_file,
    excluded_rows
):

    source_wb = load_workbook(
        calculated_file,
        data_only=True
    )

    source_ws = source_wb.active

    target_wb = load_workbook(sms_template)
    target_ws = target_wb.active

    header_row, session_rows = identify_session_structure(
        source_ws
    )

    # Build source mapping from column I onwards.
    source_headers = {}

    for col in range(SMS_SOURCE_START_COL, source_ws.max_column + 1):

        title = source_ws.cell(header_row, col).value
        key = normalise(title)

        if key:
            if key in source_headers:
                raise ValueError(
                    f"Duplicate source header: {title}"
                )

            source_headers[key] = col

    # Read SMS destination headers.
    target_headers = {}

    for col in range(1, target_ws.max_column + 1):

        title = target_ws.cell(
            SMS_HEADER_ROW,
            col
        ).value

        key = normalise(title)

        if key:
            target_headers[key] = col

    mappings = {}

    for key, target_col in target_headers.items():

        if key in source_headers:
            mappings[target_col] = source_headers[key]

    unmatched = [
        target_ws.cell(SMS_HEADER_ROW, col).value
        for col in range(1, target_ws.max_column + 1)
        if (
            normalise(
                target_ws.cell(SMS_HEADER_ROW, col).value
            )
            not in source_headers
        )
    ]

    # Clear existing data without changing formatting.
    for row in range(
        SMS_DATA_START_ROW,
        target_ws.max_row + 1
    ):

        for col in range(1, target_ws.max_column + 1):

            target_ws.cell(row, col).value = None

    destination_row = SMS_DATA_START_ROW

    for source_row in session_rows:

        if source_row in excluded_rows:
            continue

        # Skip rows without a class type.
        class_type = source_ws.cell(
            source_row,
            source_headers.get("classtype", 0)
        ).value if "classtype" in source_headers else None

        if not class_type:
            continue

        if destination_row > 2:
            copy_row_style(
                target_ws,
                destination_row - 1,
                destination_row
            )

        for target_col, source_col in mappings.items():

            value = source_ws.cell(
                source_row,
                source_col
            ).value

            if (
                isinstance(value, str)
                and value.startswith("#")
            ):
                raise ValueError(
                    f"Formula error in source row "
                    f"{source_row}, column {source_col}: "
                    f"{value}"
                )

            target = target_ws.cell(
                destination_row,
                target_col
            )

            target.value = value

            # Explicit SMS date format.
            title = normalise(
                target_ws.cell(
                    SMS_HEADER_ROW,
                    target_col
                ).value
            )

            if title == "date" and value is not None:

                if not isinstance(value, (datetime, date)):
                    raise ValueError(
                        f"Invalid SMS date in source row "
                        f"{source_row}: {value}"
                    )

                target.number_format = DATE_FORMAT

        destination_row += 1

    # Confirm there are no formulas in the SMS file.
    for row in target_ws.iter_rows():

        for cell in row:

            if (
                isinstance(cell.value, str)
                and cell.value.startswith("=")
            ):
                raise ValueError(
                    f"Formula found in SMS output: "
                    f"{cell.coordinate}"
                )

    target_wb.save(output_file)

    source_wb.close()
    target_wb.close()

    return unmatched


# ============================================================
# 12. EXPORT PDF USING EXISTING PRINT SETTINGS
# ============================================================

def export_pdf(excel_file, pdf_file, sheet_name):
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        if LIBREOFFICE:
            return export_pdf_with_libreoffice(
                excel_file,
                pdf_file
            )
        raise RuntimeError(
            "PDF export requires LibreOffice or "
            "Microsoft Excel with pywin32 installed."
        ) from exc

    excel = None
    workbook = None

    try:
        pythoncom.CoInitialize()
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        workbook = excel.Workbooks.Open(str(excel_file.resolve()))
        worksheet = workbook.Worksheets(sheet_name)
        used_range = worksheet.UsedRange

        for row in used_range.Rows:
            for cell in row.Cells:
                if cell.HasFormula:
                    continue

                value = cell.Value
                if isinstance(value, str) and "-\t" in value:
                    cell.Value = value.replace("-\t", "- ")

        worksheet.ExportAsFixedFormat(
            0,
            str(pdf_file.resolve())
        )
        workbook.Close(SaveChanges=False)
        excel.Quit()
        workbook = None
        excel = None
    except Exception as exc:
        raise RuntimeError(
            f"Excel PDF export failed: {exc}"
        ) from exc
    finally:
        if workbook is not None:
            try:
                workbook.Close(SaveChanges=False)
            except Exception:
                pass
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()

    if not pdf_file.exists():
        raise RuntimeError(
            f"Excel PDF export did not create {pdf_file.name}"
        )


def export_pdf_with_libreoffice(excel_file, pdf_file):
    temp_dir = pdf_file.parent / (
        "lo_pdf_" + uuid.uuid4().hex
    )

    temp_dir.mkdir(parents=True, exist_ok=True)

    profile = temp_dir / "profile"

    command = [
        LIBREOFFICE,
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(temp_dir),
        str(excel_file)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=180
    )

    generated_pdf = temp_dir / (
        excel_file.stem + ".pdf"
    )

    if result.returncode != 0 or not generated_pdf.exists():
        raise RuntimeError(
            f"PDF export failed:\n{result.stderr}"
        )

    shutil.move(
        str(generated_pdf),
        str(pdf_file)
    )

    shutil.rmtree(temp_dir, ignore_errors=True)


# ============================================================
# 13. PROCESS ONE SCHEDULE
# ============================================================

def process_schedule(module_code, soc_date, schedule_type):

    classification = normalise_schedule_type(schedule_type)

    print(
        f"\nProcessing {module_code} | {soc_date}"
    )

    template_file = find_module_template(module_code)

    actual_module_code = module_code.upper()

    staging_dir = OUTPUT_DIR / "staging"
    staging_dir.mkdir(exist_ok=True)

    staging_file = staging_dir / (
        f"{actual_module_code}_{soc_date:%Y%m%d}.xlsx"
    )

    # Create workbook with original template.
    session_rows, header_row, sheet_name = create_schedule_workbook(
        template_file,
        actual_module_code,
        soc_date,
        staging_file
    )

    # Excel recalculates formulas before saving the staging workbook.
    calculated_file = staging_file
    records = read_calculated_schedule(
        calculated_file
    )

    # Validate date/time sequence and overlaps.
    issues, conflicts = validate_schedule(records)

    # Filename convention.
    mm = soc_date.strftime("%m")
    mmyy = soc_date.strftime("%m%y")
    first_date = soc_date.strftime("%d%b%Y")

    module = safe_module_code(actual_module_code)

    base_name = (
        f"{mm}. {module}- "
        f"{mmyy}-{first_date}-{classification}"
    )
    date_folder = soc_date.strftime("%m. %b-%Y")

    excel_file = EXCEL_DIR / date_folder / (
        base_name + ".xlsx"
    )

    pdf_file = PDF_DIR / date_folder / (
        base_name + ".pdf"
    )

    sms_file = SMS_DIR / date_folder / (
        f"SMS_{module}- {mmyy}-{first_date}.xlsx"
    )

    for output_file in (excel_file, pdf_file, sms_file):
        output_file.parent.mkdir(parents=True, exist_ok=True)

    # Preserve original formula-bearing workbook.
    shutil.copy2(staging_file, excel_file)

    # Create PDF from the completed Excel workbook.
    export_pdf(excel_file, pdf_file, sheet_name)

    # Do not import records with non-permitted overlaps.
    unmatched = create_sms_import(
        calculated_file,
        SMS_TEMPLATE,
        sms_file,
        conflicts
    )

    # Generate report.
    report = {
        "module_code": actual_module_code,
        "soc_date": soc_date.isoformat(),
        "classification": classification,
        "session_count": len(records),
        "overlap_count": len(conflicts),
        "excluded_sms_rows": sorted(conflicts),
        "unmatched_sms_columns": unmatched,
        "validation_issues": issues,
        "excel_file": str(excel_file),
        "pdf_file": str(pdf_file),
        "sms_file": str(sms_file),
        "status": (
            "REVIEW REQUIRED"
            if issues
            else "PASSED"
        )
    }

    return report


# ============================================================
# 14. MODULE PROCESSING
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Generate module schedule workbooks, PDFs, and SMS imports."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=SOC_FILE,
        help="Module SOC CSV file (default: input/module_soc_requests.csv)",
    )
    args = parser.parse_args()
    soc_file = args.input.resolve()

    if not soc_file.exists():
        raise SystemExit(
            f"SOC input file not found: {soc_file}\n"
            "Create the CSV with module_code and soc_date columns "
            "(for example: module_soc_requests.csv)."
        )

    if not SMS_TEMPLATE.exists():
        raise FileNotFoundError(
            f"SMS template not found: {SMS_TEMPLATE}"
        )

    jobs = pd.read_csv(soc_file)

    required_columns = {
        "module_code",
        "soc_date",
        "schedule_type",
    }

    if not required_columns.issubset(jobs.columns):
        raise ValueError(
            "Input CSV must contain module_code, soc_date, "
            "and schedule_type."
        )

    reports = []

    for _, job in jobs.iterrows():

        module_code = str(
            job["module_code"]
        ).strip()

        soc_date = str(job["soc_date"])
        try:
            soc_date = parse_soc_date(job["soc_date"])
            schedule_type = normalise_schedule_type(
                job["schedule_type"]
            )

            report = process_schedule(
                module_code,
                soc_date,
                schedule_type
            )

        except Exception as exc:

            report = {
                "module_code": module_code,
                "soc_date": str(soc_date),
                "status": "FAILED / CONFIRMATION REQUIRED",
                "error": str(exc)
            }

            print(
                f"ERROR: {module_code} | {soc_date}: {exc}"
            )

        reports.append(report)

    # Consolidated report.
    report_file = REPORT_DIR / (
        f"Scheduler_Validation_Report_"
        f"{datetime.now():%Y%m%d_%H%M%S}.csv"
    )

    pd.DataFrame(reports).to_csv(
        report_file,
        index=False
    )

    print("\n===================================")
    print("MODULE SCHEDULING COMPLETED")
    print("===================================")

    print(f"Modules processed: {len(reports)}")
    print(f"Validation report: {report_file}")


if __name__ == "__main__":
    main()
