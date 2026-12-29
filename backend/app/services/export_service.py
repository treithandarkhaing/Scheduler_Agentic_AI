"""Three-format schedule exporter:
1. Excel (.xlsx): Follows '01. Full-Time-PDDS-Jan 27 V3-Jey.xlsx' format
   - Title font: Aptos
   - Body font: Calibri
   - Logo: Batch Scheduler/input/Lithan_C2S.png
2. Printable PDF (.pdf): Landscape A4 schedule
3. SMS Import (.xlsx): Exact 20-column SMS_Import Template.xlsx format
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.config import settings
from app.services.scheduling_engine import LEARNING_DESIGN_TYPES, is_synchronous, norm


def _is_sync_session(s) -> bool:
    return is_synchronous(getattr(s, "session_mode", ""))


def _format_type_mode(s) -> str:
    raw = str(getattr(s, "session_mode", None) or "").strip()
    if raw and raw.upper() not in ("SYNC", "ASYNC"):
        return raw
    stype = getattr(s, "session_type", None) or ""
    mode_short = "Sync" if _is_sync_session(s) else "Async"
    return f"{stype}-{mode_short}" if stype else mode_short

TITLE_FONT = "Aptos"
BODY_FONT = "Calibri"

NAVY = "193E6B"
NAVY_HEX = "#193E6B"
GOLD = "C5A059"
SUMMARY_BG = "F2F2F2"
HEADER_GRAY = "D0CECE"
LIGHT_BG = "F7F9FC"
BORDER_COLOR = "BFBFBF"

LOGO_CANDIDATES = [
    Path(__file__).resolve().parents[4] / "Batch Scheduler" / "input" / "Lithan_C2S.png",
    Path(__file__).resolve().parents[3] / "frontend" / "public" / "Lithan_C2S.png",
]

SMS_IMPORT_HEADERS = [
    "Class Type", "Date", "Day", "Start Time", "End Time", "Batch No",
    "Unit Code", "Unit Name", "Lecturer", "Mentor 1", "Mentor 2", "Mentor 3",
    "Assessor 1", "Assessor 2", "Internal Verifier",
    "Actual Makeup Date", "Actual Makeup Start Time", "Actual Makeup End Time",
    "Course Session ID", "Module Session ID",
]


def _find_logo() -> Path | None:
    for p in LOGO_CANDIDATES:
        if p.is_file():
            return p
    return None


def _logo_size(logo_path: Path, target_height: float) -> tuple[float, float]:
    """Compute (width, height) preserving the actual logo aspect ratio."""
    try:
        from PIL import Image as PILImage
        with PILImage.open(logo_path) as im:
            w, h = im.size
        if h > 0:
            return (target_height * (w / h), target_height)
    except Exception:
        pass
    # Fallback matching Lithan_C2S.png (~412x102)
    return (target_height * (412 / 102), target_height)


def _base_filename(request, module_code: str | None = None) -> str:
    label = request.course_name if request.request_type in ("COURSE", "QUALIFICATION") else request.module_code
    if module_code:
        label = f"{label}_{module_code}"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in (label or "schedule"))
    return f"{request.request_type}_{safe}_{request.soc_date:%Y%m%d}_{str(request.id)[:8]}"


def _ensure_outdir() -> Path:
    outdir = Path(settings.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    return outdir


def _sorted_sessions(sessions):
    return sorted(sessions, key=lambda x: (x.session_date, x.session_number))


def _thin_border() -> Border:
    thin = Side(border_style="thin", color=BORDER_COLOR)
    return Border(left=thin, right=thin, top=thin, bottom=thin)


def _style_header_row(row_cells, fill_color: str = NAVY, text_color: str = "FFFFFF"):
    thin = Side(border_style="thin", color=BORDER_COLOR)
    for cell in row_cells:
        cell.font = Font(name=TITLE_FONT, bold=True, color=text_color, size=10)
        cell.fill = PatternFill("solid", fgColor=fill_color)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=Side(border_style="medium", color=GOLD))


def export_excel(request, sessions, module_code: str | None = None) -> Path:
    """Export Excel schedule following '01. Full-Time-PDDS-Jan 27 V3-Jey.xlsx' format."""
    outdir = _ensure_outdir()
    path = outdir / f"{_base_filename(request, module_code)}.xlsx"
    ordered = _sorted_sessions(sessions)
    border = _thin_border()

    wb = Workbook()
    ws = wb.active
    sheet_title = (module_code or request.course_name or request.module_code or "Schedule")[:31]
    ws.title = sheet_title

    # Group sessions by module preserving first-appearance order
    mod_groups: dict[str, list] = {}
    for s in ordered:
        key = getattr(s, "module_code", None) or request.module_code or request.course_name or "GENERAL"
        mod_groups.setdefault(key, []).append(s)

    course_label = request.course_name or request.module_code or "Cohort Schedule"
    intake_label = f"{request.soc_date:%B %Y} intake"
    single_mod_name = None
    if module_code and ordered:
        single_mod_name = getattr(ordered[0], "module_name", None) or module_code
        title_text = f"{module_code} — {single_mod_name}"
        subtitle_text = f"{course_label}  |  {intake_label}"
    else:
        title_text = course_label
        subtitle_text = intake_label

    # Embed Lithan_C2S.png logo if available (preserving aspect ratio)
    logo_path = _find_logo()
    if logo_path:
        try:
            lw, lh = _logo_size(logo_path, 34)
            img = XLImage(str(logo_path))
            img.width = lw
            img.height = lh
            ws.add_image(img, "A1")
        except Exception:
            pass

    # Title rows (Aptos)
    ws.merge_cells("B1:H1")
    ws["B1"] = title_text
    ws["B1"].font = Font(name=TITLE_FONT, bold=True, size=14, color=NAVY)
    ws["B1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells("B2:H2")
    ws["B2"] = subtitle_text
    ws["B2"].font = Font(name=TITLE_FONT, bold=True, size=11, color="404040")
    ws["B2"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[2].height = 20

    ws.row_dimensions[3].height = 10

    # Module summary table (mirrors rows 4–13 of PDDS-Jan 27-FT)
    summary_headers = [
        "Module Order", "Module Code", "Module Name", "SOC", "EOC", "Module Duration (Hrs)", "Sessions", "Mode",
    ]
    ws.append(summary_headers)
    sum_hdr_row = ws.max_row
    for c_idx in range(1, 9):
        cell = ws.cell(sum_hdr_row, c_idx)
        cell.font = Font(name=TITLE_FONT, bold=True, size=10, color=NAVY)
        cell.fill = PatternFill("solid", fgColor=SUMMARY_BG)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[sum_hdr_row].height = 26

    # Pre-course orientation row (only for full qualification exports)
    if not module_code:
        ws.append(["Pre Course", "NA", "Orientation: Self-Onboarding", request.soc_date, request.soc_date, "", "", getattr(request, "mode", None) or "Full-Time"])
        pre_r = ws.max_row
        for c_idx in range(1, 9):
            cell = ws.cell(pre_r, c_idx)
            cell.font = Font(name=BODY_FONT, size=10)
            cell.border = border
            if c_idx in (4, 5):
                cell.number_format = "d-mmm-yy"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in (1, 2, 6, 7, 8):
                cell.alignment = Alignment(horizontal="center", vertical="center")

    for idx, (mod_code, mod_sessions) in enumerate(mod_groups.items(), start=1):
        mod_name = getattr(mod_sessions[0], "module_name", None) or mod_code
        mod_soc = mod_sessions[0].session_date
        mod_eoc = mod_sessions[-1].session_date
        mod_hrs = round(sum(float(x.duration_hours or 0) for x in mod_sessions), 1)
        ws.append([f"M{idx}", mod_code, mod_name, mod_soc, mod_eoc, mod_hrs, len(mod_sessions), getattr(request, "mode", None) or "Full-Time"])
        r = ws.max_row
        for c_idx in range(1, 9):
            cell = ws.cell(r, c_idx)
            cell.font = Font(name=BODY_FONT, size=10)
            cell.fill = PatternFill("solid", fgColor=SUMMARY_BG if idx % 2 == 0 else "FFFFFF")
            cell.border = border
            if c_idx in (4, 5):
                cell.number_format = "d-mmm-yy"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in (1, 2, 6, 7, 8):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    # Detailed CLASS SCHEDULE blocks per module (mirrors rows 18–26+ of PDDS-Jan 27-FT)
    for mod_code, mod_sessions in mod_groups.items():
        mod_name = getattr(mod_sessions[0], "module_name", None) or mod_code
        mod_soc = mod_sessions[0].session_date
        cohort_code = f"{mod_code}-{request.soc_date:%m%y}"

        ws.append([])
        ws.append(["CLASS SCHEDULE"])
        banner_r = ws.max_row
        ws.merge_cells(f"A{banner_r}:H{banner_r}")
        bcell = ws.cell(banner_r, 1)
        bcell.font = Font(name=TITLE_FONT, bold=True, size=11, color="FFFFFF")
        bcell.fill = PatternFill("solid", fgColor=NAVY)
        bcell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[banner_r].height = 24

        meta_rows = [
            ("Module Name:", mod_name),
            ("Course Name:", course_label),
            ("Cohort Code:", cohort_code),
            ("Mode:", getattr(request, "mode", None) or "Full-Time"),
            ("SOC:", mod_soc),
        ]
        for label, val in meta_rows:
            ws.append([label, "", val])
            mr = ws.max_row
            ws.merge_cells(f"A{mr}:B{mr}")
            ws.merge_cells(f"C{mr}:H{mr}")
            lcell = ws.cell(mr, 1)
            lcell.font = Font(name=TITLE_FONT, bold=True, size=10, color="FFFFFF")
            lcell.fill = PatternFill("solid", fgColor=NAVY)
            lcell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            vcell = ws.cell(mr, 3)
            vcell.font = Font(name=BODY_FONT, size=10, bold=(label == "Module Name:"))
            vcell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            if label == "SOC:":
                vcell.number_format = "d-mmm-yy"
            for c_i in range(1, 9):
                ws.cell(mr, c_i).border = border
            ws.row_dimensions[mr].height = 19

        # Exact 8 session headers from PDDS-Jan 27-FT
        ws.append([
            "Session\nNo", "Session Type - Mode", "Session Details",
            "Duration Hrs", "Faculty Name", "Date", "Day", "Time",
        ])
        sh_row = ws.max_row
        for c_idx in range(1, 9):
            cell = ws.cell(sh_row, c_idx)
            cell.font = Font(name=TITLE_FONT, bold=True, size=9.5, color="000000")
            cell.fill = PatternFill("solid", fgColor=HEADER_GRAY)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border
        ws.row_dimensions[sh_row].height = 28

        for local_no, s in enumerate(mod_sessions, start=1):
            is_sync = _is_sync_session(s)
            type_mode = _format_type_mode(s)
            hrs = float(s.duration_hours) if getattr(s, "duration_hours", None) is not None else ""
            time_str = f"{s.start_time} - {s.end_time}" if is_sync else "Before Next Sync Session"
            ws.append([
                local_no,
                type_mode,
                getattr(s, "session_details", None) or "",
                hrs,
                getattr(s, "faculty_name", None) or "TBA",
                s.session_date,
                s.day_name[:3],
                time_str,
            ])
            sr = ws.max_row
            bg = LIGHT_BG if local_no % 2 == 0 else "FFFFFF"
            for c_idx in range(1, 9):
                cell = ws.cell(sr, c_idx)
                cell.font = Font(name=BODY_FONT, size=9.5)
                cell.fill = PatternFill("solid", fgColor=bg)
                cell.border = border
                if c_idx == 6:
                    cell.number_format = "d-mmm-yy"
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif c_idx in (1, 2, 4, 5, 7, 8):
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    widths = [12, 19, 48, 12, 18, 13, 8, 22]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Second tab: Learning Design summary
    ws_ld = wb.create_sheet("Learning Design")
    ws_ld.append(["Activity Type", "Scheduled Hours"])
    _style_header_row(ws_ld[1], fill_color=NAVY)
    totals: dict[str, float] = defaultdict(float)
    for s in ordered:
        stype = norm(getattr(s, "session_type", None) or "")
        hrs = float(s.duration_hours) if getattr(s, "duration_hours", None) is not None else 0.0
        if stype:
            totals[stype] += hrs
    grand = 0.0
    for stype in LEARNING_DESIGN_TYPES:
        val = round(totals.get(stype, 0.0), 2)
        grand += val
        ws_ld.append([stype, val])
        for c_i in (1, 2):
            ws_ld.cell(ws_ld.max_row, c_i).font = Font(name=BODY_FONT, size=10)
            ws_ld.cell(ws_ld.max_row, c_i).border = border
    ws_ld.append(["TOTAL", round(grand, 2)])
    for cell in ws_ld[ws_ld.max_row]:
        cell.font = Font(name=TITLE_FONT, bold=True, color=NAVY)
        cell.fill = PatternFill("solid", fgColor=SUMMARY_BG)
        cell.border = border
    ws_ld.column_dimensions["A"].width = 22
    ws_ld.column_dimensions["B"].width = 18

    wb.save(path)
    return path


def export_sms_import(request, sessions, module_code: str | None = None) -> Path:
    """Export .xlsx matching the exact 20-column SMS_Import Template.xlsx format."""
    outdir = _ensure_outdir()
    path = outdir / f"{_base_filename(request, module_code)}_SMS_Import.xlsx"
    ordered = _sorted_sessions(sessions)

    wb = Workbook()
    ws = wb.active
    ws.title = (module_code or "Module 1")[:31]
    ws.append(SMS_IMPORT_HEADERS)
    _style_header_row(ws[1], fill_color=NAVY, text_color="FFFFFF")

    batch_no = f"{request.course_name or request.module_code or 'BATCH'}-{request.soc_date:%b%y}"
    for s in ordered:
        class_type = getattr(s, "session_type", None) or s.session_mode
        ws.append([
            class_type,
            s.session_date,
            s.day_name[:3],
            s.start_time,
            s.end_time,
            batch_no,
            getattr(s, "module_code", None) or request.module_code or "",
            getattr(s, "module_name", None) or request.course_name or "",
            getattr(s, "faculty_name", None) or "",
            "", "", "", "", "", "", "", "", "",
            f"{batch_no}-S{s.session_number:03d}",
            getattr(s, "session_code", None) or f"S{s.session_number:03d}",
        ])
        r = ws.max_row
        for c_i in range(1, len(SMS_IMPORT_HEADERS) + 1):
            ws.cell(r, c_i).font = Font(name=BODY_FONT, size=10)
        ws.cell(r, 2).number_format = "d-mmm-yy"

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:T{ws.max_row}"
    for col_idx in range(1, len(SMS_IMPORT_HEADERS) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 18
    wb.save(path)
    return path


def export_pdf(request, sessions, module_code: str | None = None) -> Path:
    """Export clean printable landscape A4 PDF schedule with Lithan logo."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise RuntimeError(
            "PDF export requires 'reportlab'. Install it with: pip install reportlab"
        ) from exc

    outdir = _ensure_outdir()
    path = outdir / f"{_base_filename(request, module_code)}.pdf"
    ordered = _sorted_sessions(sessions)

    doc = SimpleDocTemplate(
        str(path),
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    navy = colors.HexColor(NAVY_HEX)
    gold = colors.HexColor(f"#{GOLD}")
    light_bg = colors.HexColor(f"#{LIGHT_BG}")

    title_style = ParagraphStyle("TitleNavy", parent=styles["Heading1"], textColor=navy, fontSize=14, spaceAfter=2)
    meta_style = ParagraphStyle("MetaGold", parent=styles["Normal"], textColor=colors.HexColor("#334155"), fontSize=9, spaceAfter=6)
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=7.5, leading=9.5)

    if module_code and ordered:
        mod_name = getattr(ordered[0], "module_name", None) or module_code
        soc_str = ordered[0].session_date.strftime("%d-%b-%Y")
        eoc_str = ordered[-1].session_date.strftime("%d-%b-%Y")
        pdf_title = f"{module_code} — {mod_name}"
        course_prefix = f"{request.course_name} &nbsp;|&nbsp; " if request.course_name else ""
    else:
        soc_str = request.soc_date.strftime("%d-%b-%Y")
        eoc_str = request.eoc_date.strftime("%d-%b-%Y") if getattr(request, "eoc_date", None) else "TBD"
        pdf_title = f"{request.course_name or request.module_code or 'Cohort'} — Class Schedule"
        course_prefix = ""

    header_text = [
        Paragraph(pdf_title, title_style),
        Paragraph(
            f"{course_prefix}{request.soc_date:%B %Y} intake &nbsp;|&nbsp; Mode: <b>{getattr(request, 'mode', None) or 'Full-Time'}</b> "
            f"&nbsp;|&nbsp; SOC: <b>{soc_str}</b> &nbsp;|&nbsp; EOC: <b>{eoc_str}</b> "
            f"&nbsp;|&nbsp; Sessions: <b>{len(ordered)}</b>",
            meta_style,
        ),
    ]

    logo_path = _find_logo()
    elements = []
    if logo_path:
        try:
            lw, lh = _logo_size(logo_path, 12 * mm)
            logo_img = RLImage(str(logo_path), width=lw, height=lh)
            logo_col = max(lw + 4 * mm, 24 * mm)
            text_col = 273 * mm - logo_col
            hdr_tbl = Table([[logo_img, header_text]], colWidths=[logo_col, text_col])
            hdr_tbl.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]))
            elements.append(hdr_tbl)
        except Exception:
            elements.extend(header_text)
    else:
        elements.extend(header_text)

    elements.append(Spacer(1, 3 * mm))

    data = [["No", "Type - Mode", "Session Details", "Hrs", "Faculty", "Date", "Day", "Time"]]
    for idx, s in enumerate(ordered, start=1):
        is_sync = _is_sync_session(s)
        type_mode = _format_type_mode(s)
        hrs = f"{float(s.duration_hours):.1f}" if getattr(s, "duration_hours", None) is not None else "-"
        time_str = f"{s.start_time}-{s.end_time}" if is_sync else "Before Next Sync"
        data.append([
            str(idx),
            type_mode,
            Paragraph(str(getattr(s, "session_details", None) or "-"), cell_style),
            hrs,
            str(getattr(s, "faculty_name", None) or "TBA"),
            s.session_date.strftime("%d-%b-%y"),
            s.day_name[:3],
            time_str,
        ])

    col_widths = [10 * mm, 26 * mm, 120 * mm, 12 * mm, 28 * mm, 22 * mm, 14 * mm, 36 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("LINEBELOW", (0, 0), (-1, 0), 2, gold),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor(f"#{BORDER_COLOR}")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (1, -1), "CENTER"),
        ("ALIGN", (3, 0), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 1), (-1, -1), 7.5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(table)
    doc.build(elements)
    return path


def _build_cover_rows(request, sessions, learning_design_rows: list[dict] | None = None):
    """Build normalized Qualification Summary and Learning Design matrix rows."""
    ordered = _sorted_sessions(sessions)
    mod_groups: dict[str, list] = {}
    for s in ordered:
        key = getattr(s, "module_code", None) or request.module_code or request.course_name or "GENERAL"
        mod_groups.setdefault(key, []).append(s)

    summary_rows = []
    for idx, (mc, mod_sessions) in enumerate(mod_groups.items(), start=1):
        mod_name = getattr(mod_sessions[0], "module_name", None) or mc
        mod_hrs = round(sum(float(x.duration_hours or 0) for x in mod_sessions), 1)
        summary_rows.append({
            "order": f"M{idx}",
            "sl_no": idx,
            "module_code": mc,
            "module_name": mod_name,
            "soc": mod_sessions[0].session_date,
            "eoc": mod_sessions[-1].session_date,
            "hours": mod_hrs,
            "sessions": len(mod_sessions),
        })

    ld_rows = []
    if learning_design_rows:
        for idx, m in enumerate(learning_design_rows, start=1):
            mc = m.get("module_code")
            ms = mod_groups.get(mc, [])
            vals = {k: round(float(m.get(k) or 0.0), 1) for k in ("EL", "FC", "AS", "PP", "PI", "AP", "SA")}
            total = round(float(m.get("total") or sum(vals.values())), 1)
            ld_rows.append({
                "sl_no": m.get("module_order") or idx,
                "module_name": m.get("module_name") or (getattr(ms[0], "module_name", None) if ms else mc),
                "module_code": mc,
                "soc": ms[0].session_date if ms else None,
                "eoc": ms[-1].session_date if ms else None,
                **vals,
                "total": total,
            })
    else:
        for row in summary_rows:
            mc = row["module_code"]
            totals = {k: 0.0 for k in ("EL", "FC", "AS", "PP", "PI", "AP", "SA")}
            for s in mod_groups.get(mc, []):
                t = norm(getattr(s, "session_type", None) or "")
                if t == "PM":
                    t = "PP"
                if t in totals:
                    totals[t] += float(s.duration_hours or 0.0)
            vals = {k: round(v, 1) for k, v in totals.items()}
            ld_rows.append({
                "sl_no": row["sl_no"],
                "module_name": row["module_name"],
                "module_code": mc,
                "soc": row["soc"],
                "eoc": row["eoc"],
                **vals,
                "total": round(sum(vals.values()), 1),
            })
    return summary_rows, ld_rows


def export_compliance_cover_excel(request, sessions, learning_design_rows: list[dict] | None = None) -> Path:
    """Export 2-sheet compliance cover workbook: Qualification Summary + Learning Design."""
    outdir = _ensure_outdir()
    path = outdir / f"00_Compliance_Cover_{_base_filename(request)}.xlsx"
    summary_rows, ld_rows = _build_cover_rows(request, sessions, learning_design_rows)
    border = _thin_border()

    course_label = request.course_name or request.module_code or "Qualification"
    intake_label = f"{request.soc_date:%B %Y} intake"
    countries = ", ".join(getattr(request, "holiday_countries", None) or []) or "Default"
    eoc_str = request.eoc_date.strftime("%d-%b-%Y") if getattr(request, "eoc_date", None) else "TBD"

    wb = Workbook()
    ws = wb.active
    ws.title = "Qualification Summary"

    logo_path = _find_logo()
    if logo_path:
        try:
            lw, lh = _logo_size(logo_path, 34)
            img = XLImage(str(logo_path))
            img.width = lw
            img.height = lh
            ws.add_image(img, "A1")
        except Exception:
            pass

    ws.merge_cells("B1:G1")
    ws["B1"] = f"{course_label} — Qualification Summary"
    ws["B1"].font = Font(name=TITLE_FONT, bold=True, size=14, color=NAVY)
    ws["B1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells("B2:G2")
    ws["B2"] = (
        f"{intake_label}  |  Mode: {getattr(request, 'mode', None) or 'Full-Time'}  |  "
        f"SOC: {request.soc_date:%d-%b-%Y} → EOC: {eoc_str}  |  Countries: {countries}"
    )
    ws["B2"].font = Font(name=TITLE_FONT, bold=True, size=10.5, color="404040")
    ws["B2"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[2].height = 20
    ws.row_dimensions[3].height = 10

    headers = ["Module Order", "Module Code", "Module Name", "SOC", "EOC", "Duration (Hrs)", "Sessions"]
    ws.append(headers)
    _style_header_row(ws[ws.max_row], fill_color=NAVY, text_color="FFFFFF")
    ws.row_dimensions[ws.max_row].height = 26

    tot_hrs = 0.0
    tot_sess = 0
    for idx, row in enumerate(summary_rows, start=1):
        tot_hrs += row["hours"]
        tot_sess += row["sessions"]
        ws.append([row["order"], row["module_code"], row["module_name"], row["soc"], row["eoc"], row["hours"], row["sessions"]])
        r_idx = ws.max_row
        bg = LIGHT_BG if idx % 2 == 0 else "FFFFFF"
        for c_i in range(1, 8):
            cell = ws.cell(r_idx, c_i)
            cell.font = Font(name=BODY_FONT, size=10, bold=(c_i in (1, 2)))
            cell.fill = PatternFill("solid", fgColor=bg)
            cell.border = border
            if c_i in (4, 5):
                cell.number_format = "d-mmm-yy"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_i in (1, 2, 6, 7):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    ws.append(["TOTAL", f"{len(summary_rows)} modules", "", "", "", round(tot_hrs, 1), tot_sess])
    tr = ws.max_row
    for c_i in range(1, 8):
        cell = ws.cell(tr, c_i)
        cell.font = Font(name=TITLE_FONT, bold=True, size=10, color=NAVY)
        cell.fill = PatternFill("solid", fgColor=SUMMARY_BG)
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for i, w in enumerate([14, 20, 46, 13, 13, 15, 11], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Sheet 2: Learning Design compliance matrix
    ws_ld = wb.create_sheet("Learning Design")
    ws_ld.merge_cells("A1:M1")
    ws_ld["A1"] = f"{course_label} — Learning Design Matrix ({intake_label})"
    ws_ld["A1"].font = Font(name=TITLE_FONT, bold=True, size=13, color=NAVY)
    ws_ld["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws_ld.row_dimensions[1].height = 24

    ld_headers = [
        "Sl No", "Module Names", "Module Code", "SOC", "EOC",
        "E-Learning (Async)", "Flipped Class (Sync)", "MS-Assignments (Sync)",
        "MS – Project Mentoring (Sync)", "MS-Project Implementation (Async)",
        "MS-Additional Practice (Async)", "Assessment (Sync)", "Total Hours",
    ]
    ws_ld.append(ld_headers)
    _style_header_row(ws_ld[ws_ld.max_row], fill_color=HEADER_GRAY, text_color="000000")
    ws_ld.row_dimensions[ws_ld.max_row].height = 36

    col_totals = {k: 0.0 for k in ("EL", "FC", "AS", "PP", "PI", "AP", "SA", "total")}
    for idx, row in enumerate(ld_rows, start=1):
        for k in col_totals:
            col_totals[k] += float(row.get(k) or 0.0)
        ws_ld.append([
            row["sl_no"], row["module_name"], row["module_code"], row["soc"], row["eoc"],
            row["EL"], row["FC"], row["AS"], row["PP"], row["PI"], row["AP"], row["SA"], row["total"],
        ])
        r_idx = ws_ld.max_row
        bg = LIGHT_BG if idx % 2 == 0 else "FFFFFF"
        for c_i in range(1, 14):
            cell = ws_ld.cell(r_idx, c_i)
            cell.font = Font(name=BODY_FONT, size=9.5, bold=(c_i in (3, 13)))
            cell.fill = PatternFill("solid", fgColor=bg)
            cell.border = border
            if c_i in (4, 5) and cell.value is not None:
                cell.number_format = "d-mmm-yy"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_i == 2:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="center", vertical="center")

    ws_ld.append([
        "", "TOTAL", f"{len(ld_rows)} modules", "", "",
        round(col_totals["EL"], 1), round(col_totals["FC"], 1), round(col_totals["AS"], 1),
        round(col_totals["PP"], 1), round(col_totals["PI"], 1), round(col_totals["AP"], 1),
        round(col_totals["SA"], 1), round(col_totals["total"], 1),
    ])
    lr = ws_ld.max_row
    for c_i in range(1, 14):
        cell = ws_ld.cell(lr, c_i)
        cell.font = Font(name=TITLE_FONT, bold=True, size=9.5, color=NAVY)
        cell.fill = PatternFill("solid", fgColor=SUMMARY_BG)
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for i, w in enumerate([7, 34, 18, 11, 11, 12, 12, 13, 14, 15, 14, 11, 12], start=1):
        ws_ld.column_dimensions[get_column_letter(i)].width = w

    wb.save(path)
    return path


def export_compliance_cover_pdf(request, sessions, learning_design_rows: list[dict] | None = None) -> Path:
    """Export landscape A4 compliance cover PDF: Qualification Summary + Learning Design Matrix."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise RuntimeError(
            "PDF export requires 'reportlab'. Install it with: pip install reportlab"
        ) from exc

    outdir = _ensure_outdir()
    path = outdir / f"00_Compliance_Cover_{_base_filename(request)}.pdf"
    summary_rows, ld_rows = _build_cover_rows(request, sessions, learning_design_rows)

    doc = SimpleDocTemplate(
        str(path),
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    navy = colors.HexColor(NAVY_HEX)
    gold = colors.HexColor(f"#{GOLD}")
    light_bg = colors.HexColor(f"#{LIGHT_BG}")
    summary_bg = colors.HexColor(f"#{SUMMARY_BG}")

    title_style = ParagraphStyle("CoverTitle", parent=styles["Heading1"], textColor=navy, fontSize=14, spaceAfter=2)
    meta_style = ParagraphStyle("CoverMeta", parent=styles["Normal"], textColor=colors.HexColor("#334155"), fontSize=9, spaceAfter=6)
    cell_style = ParagraphStyle("CoverCell", parent=styles["Normal"], fontSize=7.5, leading=9.5)
    ld_hdr_style = ParagraphStyle("LDHdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=6.8, leading=8.2, alignment=1, textColor=colors.white)

    course_label = request.course_name or request.module_code or "Qualification"
    eoc_str = request.eoc_date.strftime("%d-%b-%Y") if getattr(request, "eoc_date", None) else "TBD"
    countries = ", ".join(getattr(request, "holiday_countries", None) or []) or "Default"

    def _header_block(heading: str):
        text = [
            Paragraph(heading, title_style),
            Paragraph(
                f"{request.soc_date:%B %Y} intake &nbsp;|&nbsp; Mode: <b>{getattr(request, 'mode', None) or 'Full-Time'}</b> "
                f"&nbsp;|&nbsp; SOC: <b>{request.soc_date:%d-%b-%Y}</b> &nbsp;|&nbsp; EOC: <b>{eoc_str}</b> "
                f"&nbsp;|&nbsp; Countries: <b>{countries}</b>",
                meta_style,
            ),
        ]
        logo_path = _find_logo()
        if logo_path:
            try:
                lw, lh = _logo_size(logo_path, 12 * mm)
                logo_img = RLImage(str(logo_path), width=lw, height=lh)
                logo_col = max(lw + 4 * mm, 24 * mm)
                text_col = 273 * mm - logo_col
                hdr_tbl = Table([[logo_img, text]], colWidths=[logo_col, text_col])
                hdr_tbl.setStyle(TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (0, 0), 0),
                    ("RIGHTPADDING", (0, 0), (0, 0), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]))
                return hdr_tbl
            except Exception:
                pass
        return Table([[text]], colWidths=[273 * mm])

    elements = [_header_block(f"{course_label} — Qualification Summary"), Spacer(1, 4 * mm)]

    sum_data = [["Order", "Module Code", "Module Name", "SOC", "EOC", "Hrs", "Sessions"]]
    tot_hrs = 0.0
    tot_sess = 0
    for row in summary_rows:
        tot_hrs += row["hours"]
        tot_sess += row["sessions"]
        sum_data.append([
            row["order"],
            row["module_code"],
            Paragraph(str(row["module_name"]), cell_style),
            row["soc"].strftime("%d-%b-%y") if row["soc"] else "—",
            row["eoc"].strftime("%d-%b-%y") if row["eoc"] else "—",
            f"{row['hours']:.1f}",
            str(row["sessions"]),
        ])
    sum_data.append(["TOTAL", f"{len(summary_rows)} modules", "", "", "", f"{tot_hrs:.1f}", str(tot_sess)])

    sum_tbl = Table(sum_data, colWidths=[18 * mm, 42 * mm, 121 * mm, 26 * mm, 26 * mm, 20 * mm, 20 * mm], repeatRows=1)
    sum_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("LINEBELOW", (0, 0), (-1, 0), 2, gold),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, light_bg]),
        ("BACKGROUND", (0, -1), (-1, -1), summary_bg),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, -1), (-1, -1), navy),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor(f"#{BORDER_COLOR}")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (1, -1), "CENTER"),
        ("ALIGN", (3, 0), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    elements.append(sum_tbl)

    # Page 2: Learning Design Matrix
    elements.append(PageBreak())
    elements.append(_header_block(f"{course_label} — Learning Design Matrix"))
    elements.append(Spacer(1, 4 * mm))

    ld_headers = [
        Paragraph("Sl No", ld_hdr_style),
        Paragraph("Module Names", ld_hdr_style),
        Paragraph("Module Code", ld_hdr_style),
        Paragraph("SOC", ld_hdr_style),
        Paragraph("EOC", ld_hdr_style),
        Paragraph("E-Learning<br/>(Async)", ld_hdr_style),
        Paragraph("Flipped Class<br/>(Sync)", ld_hdr_style),
        Paragraph("MS-Assign.<br/>(Sync)", ld_hdr_style),
        Paragraph("MS-Proj.<br/>Mentor (Sync)", ld_hdr_style),
        Paragraph("MS-Proj.<br/>Impl. (Async)", ld_hdr_style),
        Paragraph("MS-Add.<br/>Prac. (Async)", ld_hdr_style),
        Paragraph("Assess.<br/>(Sync)", ld_hdr_style),
        Paragraph("Total<br/>Hours", ld_hdr_style),
    ]
    ld_data = [ld_headers]
    ct = {k: 0.0 for k in ("EL", "FC", "AS", "PP", "PI", "AP", "SA", "total")}
    for row in ld_rows:
        for k in ct:
            ct[k] += float(row.get(k) or 0.0)
        ld_data.append([
            str(row["sl_no"]),
            Paragraph(str(row["module_name"]), cell_style),
            row["module_code"],
            row["soc"].strftime("%d-%b-%y") if row["soc"] else "—",
            row["eoc"].strftime("%d-%b-%y") if row["eoc"] else "—",
            f"{row['EL']:.1f}", f"{row['FC']:.1f}", f"{row['AS']:.1f}",
            f"{row['PP']:.1f}", f"{row['PI']:.1f}", f"{row['AP']:.1f}",
            f"{row['SA']:.1f}", f"{row['total']:.1f}",
        ])
    ld_data.append([
        "", "TOTAL", f"{len(ld_rows)} mod.", "", "",
        f"{ct['EL']:.1f}", f"{ct['FC']:.1f}", f"{ct['AS']:.1f}",
        f"{ct['PP']:.1f}", f"{ct['PI']:.1f}", f"{ct['AP']:.1f}",
        f"{ct['SA']:.1f}", f"{ct['total']:.1f}",
    ])

    ld_widths = [11 * mm, 53 * mm, 32 * mm, 19 * mm, 19 * mm, 18 * mm, 18 * mm, 18 * mm, 19 * mm, 19 * mm, 19 * mm, 14 * mm, 14 * mm]
    ld_tbl = Table(ld_data, colWidths=ld_widths, repeatRows=1)
    ld_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("LINEBELOW", (0, 0), (-1, 0), 2, gold),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, light_bg]),
        ("BACKGROUND", (0, -1), (-1, -1), summary_bg),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, -1), (-1, -1), navy),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor(f"#{BORDER_COLOR}")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 0), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 1), (-1, -1), 7.2),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(ld_tbl)
    doc.build(elements)
    return path


def export_by_format(request, sessions, output_format: str, module_code: str | None = None) -> Path:
    fmt = (output_format or "excel").strip().lower()
    if fmt in ("excel", "xlsx"):
        return export_excel(request, sessions, module_code=module_code)
    if fmt == "pdf":
        return export_pdf(request, sessions, module_code=module_code)
    if fmt in ("sms", "sms_import"):
        return export_sms_import(request, sessions, module_code=module_code)
    raise ValueError(f"Unsupported export format '{output_format}'. Use 'excel', 'pdf', or 'sms'.")


def export_request(request, sessions) -> Path:
    """Backward-compatible default Excel export."""
    return export_excel(request, sessions)
