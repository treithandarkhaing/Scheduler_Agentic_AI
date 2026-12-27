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
from app.services.scheduling_engine import LEARNING_DESIGN_TYPES, norm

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
    sheet_title = (request.course_name or request.module_code or "Schedule")[:31]
    ws.title = sheet_title

    # Group sessions by module preserving first-appearance order
    mod_groups: dict[str, list] = {}
    for s in ordered:
        key = getattr(s, "module_code", None) or request.module_code or request.course_name or "GENERAL"
        mod_groups.setdefault(key, []).append(s)

    course_label = request.course_name or request.module_code or "Cohort Schedule"
    intake_label = f"{request.soc_date:%B %Y} intake"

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
    ws["B1"] = course_label
    ws["B1"].font = Font(name=TITLE_FONT, bold=True, size=14, color=NAVY)
    ws["B1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells("B2:H2")
    ws["B2"] = intake_label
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

    # Pre-course orientation row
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
            stype = getattr(s, "session_type", None) or ""
            mode_short = "Sync" if str(s.session_mode).upper() == "SYNC" else "Async"
            type_mode = f"{stype}-{mode_short}" if stype else mode_short
            hrs = float(s.duration_hours) if getattr(s, "duration_hours", None) is not None else ""
            time_str = f"{s.start_time} - {s.end_time}" if mode_short == "Sync" else "Before Next Sync Session"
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
    ws.title = "Module 1"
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

    eoc_str = request.eoc_date.strftime("%d-%b-%Y") if getattr(request, "eoc_date", None) else "TBD"
    header_text = [
        Paragraph(f"{request.course_name or request.module_code or 'Cohort'} — Class Schedule", title_style),
        Paragraph(
            f"{request.soc_date:%B %Y} intake &nbsp;|&nbsp; Mode: <b>{getattr(request, 'mode', None) or 'Full-Time'}</b> "
            f"&nbsp;|&nbsp; SOC: <b>{request.soc_date:%d-%b-%Y}</b> &nbsp;|&nbsp; EOC: <b>{eoc_str}</b> "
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
        stype = getattr(s, "session_type", None) or ""
        mode_short = "Sync" if str(s.session_mode).upper() == "SYNC" else "Async"
        type_mode = f"{stype}-{mode_short}" if stype else mode_short
        hrs = f"{float(s.duration_hours):.1f}" if getattr(s, "duration_hours", None) is not None else "-"
        time_str = f"{s.start_time}-{s.end_time}" if mode_short == "Sync" else "Before Next Sync"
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
