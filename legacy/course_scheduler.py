from __future__ import annotations

import argparse
import sys
from zipfile import BadZipFile
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from course_scheduler_v1 import (
    INPUT_FILE,
    OUTPUT_DIR,
    ScheduledSession,
    Session,
    add_months,
    allowed_weekdays,
    create_schedule,
    distribute_ap_hours,
    learning_design_issues,
    next_available_output_path,
    parse_date,
    parse_permitted_days,
    read_requests,
    request_value,
    session_from_row,
    write_template_schedule_workbook,
)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT_DIR = BASE_DIR / "input"
DEFAULT_TEMPLATE_DIR = BASE_DIR / "templates" / "courses"
DEFAULT_OUTPUT_DIR = BASE_DIR / "output" / "Excel"
DAY_NAME_TO_NUM = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}


def load_holidays(input_dir: Path) -> frozenset[pd.Timestamp]:
    holiday_files = sorted(
        path for path in input_dir.glob("holidays*.xlsx") if path.is_file()
    )
    if not holiday_files:
        raise FileNotFoundError(f"Could not find a holidays file in {input_dir}.")

    try:
        holidays = pd.read_excel(
            holiday_files[0],
            sheet_name="Holidays",
            engine="openpyxl",
        )
    except (KeyError, OSError, ValueError, BadZipFile, InvalidFileException) as error:
        raise ValueError(
            f"Could not read the Holidays sheet from {holiday_files[0]}: {error}"
        ) from error
    if "Date" not in holidays.columns:
        raise ValueError(f"The Holidays sheet in {holiday_files[0]} must contain a 'Date' column.")
    return frozenset(
        pd.Timestamp(value).normalize()
        for value in holidays["Date"].dropna().unique()
    )


def parse_hours(value: object) -> float:
    if pd.isna(value):
        return 0.0

    text = str(value).strip().lower()
    for label, hours in (("30 min", 0.5), ("45 min", 0.75), ("60 min", 1.0)):
        if label in text:
            return hours
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def parse_weekdays(value: object) -> list[int]:
    if not isinstance(value, str):
        raise ValueError(f"Expected a comma-separated weekday list, got {value!r}.")

    try:
        weekdays = [
            DAY_NAME_TO_NUM[day.strip().lower()[:3]]
            for day in value.split(",")
            if day.strip()
        ]
    except KeyError as error:
        raise ValueError(f"Unknown weekday {error.args[0]!r} in {value!r}.") from error
    if not weekdays:
        raise ValueError("At least one permitted weekday must be configured.")
    return weekdays


def find_valid_date(
    start_date: pd.Timestamp,
    session_mode: str,
    session_type: str,
    date_tracker: dict[pd.Timestamp, dict[str, Any]],
    holiday_set: frozenset[pd.Timestamp],
    sync_allowed: list[int],
    async_allowed: list[int],
) -> pd.Timestamp:
    current_date = start_date
    allowed_weekdays = async_allowed if session_mode == "Async" else sync_allowed
    while True:
        if current_date.weekday() in allowed_weekdays:
            if current_date.weekday() < 6 and current_date not in holiday_set:
                day_info = date_tracker.get(
                    current_date, {"Sync": 0, "Async": 0, "types": set()}
                )
                is_sa_session = session_type == "SA"
                has_any_session = day_info["Sync"] > 0 or day_info["Async"] > 0
                has_sa_session = "SA" in day_info["types"]

                if not (is_sa_session and has_any_session) and not (
                    not is_sa_session and has_sa_session
                ):
                    if day_info[session_mode] < 1 and session_type not in day_info["types"]:
                        return current_date
        current_date += pd.Timedelta(days=1)


def validate_columns(
    dataframe: pd.DataFrame,
    required_columns: tuple[str, ...],
    sheet_name: str,
) -> None:
    missing_columns = sorted(set(required_columns) - set(dataframe.columns))
    if missing_columns:
        missing = ", ".join(missing_columns)
        raise ValueError(f"{sheet_name} is missing required columns: {missing}.")


def load_course_template_sheets(
    template_path: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    topics = pd.read_excel(
        template_path,
        sheet_name="Topics Master",
        engine="openpyxl",
    )
    learning_design = pd.read_excel(
        template_path,
        sheet_name="Learning Design ",
        header=1,
        engine="openpyxl",
    )

    learning_design_columns = ("Module Order", "Module Names", "Module Code")
    if not set(learning_design_columns).issubset(learning_design.columns):
        raw_learning_design = pd.read_excel(
            template_path,
            sheet_name="Learning Design ",
            header=None,
            engine="openpyxl",
        )
        if raw_learning_design.shape[1] < 3:
            validate_columns(learning_design, learning_design_columns, "Learning Design")

        module_orders = pd.to_numeric(raw_learning_design.iloc[:, 0], errors="coerce")
        module_codes = raw_learning_design.iloc[:, 2]
        module_rows = raw_learning_design.loc[
            module_orders.notna()
            & module_codes.map(lambda value: isinstance(value, str) and "-" in value),
            [0, 1, 2],
        ].copy()
        module_rows.columns = learning_design_columns
        learning_design = module_rows

    validate_columns(learning_design, learning_design_columns, "Learning Design")
    if "Module Code" not in topics.columns:
        validate_columns(topics, ("Session Code",), "Topics Master")
        topics = topics.copy()
        topics["Module Code"] = topics["Session Code"].map(
            session_module_prefix
        )

    validate_columns(
        topics,
        ("Module Code", "Session ID", "Session Code", "Session Type", "Hours"),
        "Topics Master",
    )

    if "Session Mode" in topics.columns:
        session_modes = topics["Session Mode"].fillna("").astype(str).str.strip()
        if not session_modes.str.contains("-", regex=False).any():
            activities = topics["Session Type"].fillna("").astype(str).str.strip()
            mode_suffixes = session_modes.map(
                lambda value: "Async" if "async" in value.casefold() else "Sync"
            )
            topics["Session Mode"] = activities + "-" + mode_suffixes

    if "SMS Class Type" not in topics.columns:
        topics["SMS Class Type"] = topics.get("SA", "TBD")

    return learning_design, topics


def session_module_prefix(session_code: object) -> str | None:
    if not isinstance(session_code, str):
        return None
    parts = session_code.strip().split("-")
    if len(parts) < 3:
        return None
    return "-".join(parts[:-1])


def sessions_for_module(
    topics: pd.DataFrame,
    module_code: str,
) -> pd.DataFrame:
    module_codes = topics["Module Code"].fillna("").astype(str).str.strip()
    matches = module_codes.str.casefold() == module_code.casefold()
    if matches.any():
        return topics.loc[matches]

    module_suffix = module_code.rsplit("-", maxsplit=1)[-1].casefold()
    suffix_matches = (
        module_codes.str.rsplit("-", n=1).str[-1].str.casefold() == module_suffix
    )
    matching_codes = module_codes.loc[suffix_matches].unique()
    if len(matching_codes) > 1:
        raise ValueError(
            f"Module {module_code!r} matches multiple Topics Master codes: "
            f"{', '.join(matching_codes)}."
        )
    return topics.loc[suffix_matches]


def process_course(
    course_row: pd.Series,
    holiday_set: frozenset[pd.Timestamp],
    template_dir: Path,
    input_dir: Path,
    output_dir: Path,
) -> None:
    course_name = course_row['course_name']
    soc = pd.Timestamp(course_row['soc_date']).normalize()
    duration = int(course_row['duration_in_months'])
    eoc = (soc + pd.DateOffset(months=duration) - pd.Timedelta(days=1)).normalize()

    weekday_timing = course_row['weekday_timing']
    weekend_timing = course_row['weekend_timing']

    # Resolve template path
    course_template_path = template_dir / f"{course_name}-Template.xlsx"
    if not course_template_path.is_file():
        raise FileNotFoundError(
            f"Template not found for {course_name}: {course_template_path}."
        )

    print(f"\nProcessing schedule logic for {course_name} starting from {soc.strftime('%d-%b-%Y')}...")

    # Map weekdays to integers (Mon=0 to Sun=6)
    sync_allowed_days = parse_weekdays(course_row['sync_session_days'])
    async_allowed_days = parse_weekdays(course_row['async_session_days'])
    if 2 not in async_allowed_days:
        async_allowed_days.append(2)

    # Load Topics Master sheet and Learning Design sheet
    ld_df_cur, tm_df_cur = load_course_template_sheets(course_template_path)

    # Read Cell B1 from original workbook sheet directly to get dynamic course title dynamically
    wb_temp = openpyxl.load_workbook(course_template_path, data_only=True)
    try:
        sheet_temp = wb_temp["Learning Design "]
        course_title_extracted = str(sheet_temp["B1"].value or "").strip()
    finally:
        wb_temp.close()
    if not course_title_extracted:
        course_title_extracted = f"(SCTP) WSQ Diploma in Infocomm Technology ({course_name})"

    ld_clean_cur = ld_df_cur.dropna(subset=['Module Order', 'Module Code']).copy()
    ld_clean_cur['Module Order'] = ld_clean_cur['Module Order'].astype(int)
    ld_clean_cur['Module Code'] = ld_clean_cur['Module Code'].astype(str).str.strip()
    ld_clean_cur['Module Names'] = ld_clean_cur['Module Names'].astype(str).str.strip()

    tm_df_clean = tm_df_cur.dropna(subset=['Module Code', 'Session ID']).copy()
    tm_df_clean['Module Code'] = tm_df_clean['Module Code'].astype(str).str.strip()
    tm_df_clean['Session ID'] = tm_df_clean['Session ID'].astype(int)
    tm_df_clean['Session Type'] = tm_df_clean['Session Type'].astype(str).str.strip()
    tm_df_clean['Hours_Cleaned'] = tm_df_clean['Hours'].apply(parse_hours)

    modules_ordered = ld_clean_cur.sort_values(by='Module Order')['Module Code'].unique()
    all_sessions = []

    for m_code in modules_ordered:
        m_sessions = sessions_for_module(tm_df_clean, m_code).sort_values(by='Session ID').copy()
        session_no = 1
        for _, s_row in m_sessions.iterrows():
            s_type = s_row['Session Type']
            all_sessions.append({
                'Module Code': m_code,
                'Session No': session_no,
                'Session ID': s_row.get('Session ID'),
                'Session Code': s_row.get('Session Code'),
                'Session Mode': s_row.get('Session Mode'),
                'Session Type': s_type,
                'Session Details': s_row.get('Topics', s_row.get('Session Topic/ Topic ', '')),
                'Duration Hrs': s_row['Hours_Cleaned'],
                'Faculty Name': s_row.get('Faculty', 'TBA'),
                'SMS Class Type': s_row.get('SMS Class Type', 'TBD')
            })
            session_no += 1

    schedule_df, temp_sched = build_schedule_frame(
        all_sessions,
        soc,
        eoc,
        holiday_set,
        sync_allowed_days,
        async_allowed_days,
        weekday_timing,
        weekend_timing,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"wsq_diploma_schedule_{course_name}_{soc.strftime('%d-%b-%Y')}.xlsx"
    write_course_workbook(
        course_name,
        soc,
        course_title_extracted,
        ld_clean_cur,
        temp_sched,
        input_dir,
        output_path,
    )
    print(f"Successfully exported customized layout sheet to: {output_path}")


def write_course_workbook(
    course_name: str,
    soc: pd.Timestamp,
    course_title_extracted: str,
    ld_clean_cur: pd.DataFrame,
    temp_sched: pd.DataFrame,
    input_dir: Path,
    output_path: Path,
) -> None:
    # 3. Create styled Openpyxl workbook layout dynamically
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Course Schedule"
    ws.views.sheetView[0].showGridLines = False

    # Style configs
    font_bold_14_blue = Font(name='Calibri', size=14, bold=True, color='1F4E79')
    font_bold_14_white = Font(name='Calibri', size=14, bold=True, color='FFFFFF')
    font_bold_11_white = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    font_bold_11_black = Font(name='Calibri', size=11, bold=True, color='000000')
    font_regular_11 = Font(name='Calibri', size=11)

    fill_navy_light = PatternFill(start_color='17375E', end_color='17375E', fill_type='solid')
    fill_grey_header = PatternFill(start_color='D9D9D9', end_color='D9D9D9', fill_type='solid')
    fill_white = PatternFill(start_color='FFFFFF', end_color='FFFFFF', fill_type='solid')

    thin_border_side = Side(style='thin', color='BFBFBF')
    thin_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

    align_center = Alignment(horizontal='center', vertical='center', wrap_text=True)
    align_left = Alignment(horizontal='left', vertical='center')
    align_right = Alignment(horizontal='right', vertical='center')

    # Title info
    ws["B1"] = course_title_extracted
    ws.merge_cells("B1:H1")
    ws["B1"].font = font_bold_14_blue
    ws["B1"].alignment = align_center

    ws["B2"] = f"{soc.strftime('%B %Y')} intake"
    ws.merge_cells("B2:H2")
    ws["B2"].font = font_bold_14_blue
    ws["B2"].alignment = align_center

    # Row 4: Summary Table Header
    summary_headers = [
        "Module Order", "Module Code", "Module Name", "", "SOC", "EOC", "Module Duration", "Session ID"
    ]
    ws.row_dimensions[4].height = 40
    for col_idx, text in enumerate(summary_headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=text)
        cell.font = Font(name='Calibri', size=11, bold=True)
        cell.alignment = align_center
        if col_idx <= 6:
            cell.border = thin_border

    # Build Part 1 summary block dynamically
    module_summary = []
    for idx, m_row in ld_clean_cur.sort_values(by='Module Order').iterrows():
        m_code = m_row['Module Code']
        m_name = m_row['Module Names']
        m_order = f"M{m_row['Module Order']}"

        m_sched = temp_sched[
            temp_sched["Module_Prefix"].astype("string").str.casefold()
            == m_code.casefold()
        ]
        if not m_sched.empty:
            m_soc = m_sched['Parsed_Date'].min()
            m_eoc = m_sched['Parsed_Date'].max()
            m_duration = f"1 Month"
            m_sessions = len(m_sched)
        else:
            m_soc = soc
            m_eoc = soc
            m_duration = "1 Month"
            m_sessions = 0

        module_summary.append((m_order, m_code, m_name, "", m_soc, m_eoc, m_duration, m_sessions))

    current_row = 5
    for item in module_summary:
        ws.row_dimensions[current_row].height = 20
        for col_idx, val in enumerate(item, start=1):
            cell = ws.cell(row=current_row, column=col_idx, value=val)
            cell.font = font_regular_11
            if col_idx in [1, 5, 6]:
                cell.alignment = align_center
            elif col_idx in [2, 3]:
                cell.alignment = align_left
            elif col_idx in [7, 8]:
                cell.alignment = align_right

            if col_idx in [5, 6] and isinstance(val, pd.Timestamp):
                cell.number_format = 'd-mmm-yy'

            if col_idx <= 6:
                cell.border = thin_border
        current_row += 1

    # Part 2: Schedule Blocks per Module starting from Row 14
    start_idx = 14
    for m_idx, (_, m_row) in enumerate(
        ld_clean_cur.sort_values(by='Module Order').iterrows(), start=1
    ):
        m_code = m_row["Module Code"]
        m_name = m_row["Module Names"]

        m_sched = temp_sched[
            temp_sched["Module_Prefix"].astype("string").str.casefold()
            == m_code.casefold()
        ]
        if m_sched.empty:
            continue

        ws.cell(row=start_idx, column=1, value=course_title_extracted)
        ws.merge_cells(start_row=start_idx, start_column=1, end_row=start_idx, end_column=8)
        ws.cell(row=start_idx, column=1).font = font_bold_14_blue
        ws.cell(row=start_idx, column=1).alignment = align_center

        ws.cell(row=start_idx+1, column=1, value=f"{soc.strftime('%B %Y')} intake")
        ws.merge_cells(start_row=start_idx+1, start_column=1, end_row=start_idx+1, end_column=8)
        ws.cell(row=start_idx+1, column=1).font = font_bold_14_blue
        ws.cell(row=start_idx+1, column=1).alignment = align_center

        ws.cell(row=start_idx+3, column=1, value="CLASS SCHEDULE")
        ws.merge_cells(start_row=start_idx+3, start_column=1, end_row=start_idx+3, end_column=8)
        cs_cell = ws.cell(row=start_idx+3, column=1)
        cs_cell.font = font_bold_14_white
        cs_cell.fill = fill_navy_light
        cs_cell.alignment = align_center
        ws.row_dimensions[start_idx+3].height = 25

        meta_data = [
            ("Module Name:", m_name),
            ("Course Name:", course_title_extracted),
            ("Cohort Code:", f"{m_code}-{m_sched['Parsed_Date'].min().strftime('%m%y')}"),
            ("Mode :", "Full-Time" if "FT" in course_name else "Part-Time"),
            ("SOC :", m_sched['Parsed_Date'].min().strftime('%d-%b-%Y'))
        ]

        for offset, (lbl, val) in enumerate(meta_data):
            r = start_idx + 4 + offset
            ws.row_dimensions[r].height = 28

            # Setup styles, borders and fills individually across all target columns, then merge.
            for col_col in range(1, 9):
                cell_style = ws.cell(row=r, column=col_col)
                cell_style.border = thin_border
                
                # Formatting rules depending on label vs value section
                if offset == 4:
                    if col_col in [1, 2]:
                        cell_style.fill = fill_navy_light
                    elif col_col in [3, 4, 5]:
                        cell_style.fill = fill_white
                    elif col_col in [6, 7, 8]:
                        cell_style.fill = fill_navy_light
                else:
                    if col_col in [1, 2]:
                        cell_style.fill = fill_navy_light
                    else:
                        cell_style.fill = fill_white

            # Apply text values, alignment, and fonts
            lbl_cell = ws.cell(row=r, column=1, value=lbl)
            lbl_cell.font = font_bold_11_white
            lbl_cell.alignment = align_left

            if offset == 4:
                val_cell = ws.cell(row=r, column=3, value=val)
                val_cell.font = font_bold_11_black
                val_cell.alignment = align_left

                orient_cell = ws.cell(row=r, column=6, value="Orientation: Self-Onboarding")
                orient_cell.font = font_bold_11_white
                orient_cell.alignment = align_center

                ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
                ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=5)
                ws.merge_cells(start_row=r, start_column=6, end_row=r, end_column=8)
            else:
                val_cell = ws.cell(row=r, column=3, value=val)
                val_cell.font = font_bold_11_black
                val_cell.alignment = align_left

                ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
                ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=8)

        sched_headers = [
            "Session No", "Session Type - Mode", "Session Details", "Duration", "Faculty Name", "Date", "Day", "Time"
        ]
        ws.row_dimensions[start_idx+9].height = 28
        for col_c, header_text in enumerate(sched_headers, start=1):
            cell = ws.cell(row=start_idx+9, column=col_c, value=header_text)
            cell.font = font_bold_11_black
            cell.fill = fill_grey_header
            cell.alignment = align_center
            cell.border = thin_border

        start_col_letter = get_column_letter(1)
        end_col_letter = get_column_letter(len(sched_headers))
        ws.auto_filter.ref = f"{start_col_letter}{start_idx+9}:{end_col_letter}{start_idx+9}"

        session_row_idx = start_idx + 10
        for s_idx, s_row in m_sched.iterrows():
            ws.row_dimensions[session_row_idx].height = 22
            row_data = [
                s_row['Session No'],
                s_row['Session Type - Mode'],
                s_row['Session Details'],
                s_row['Duration Hrs'],
                s_row['Faculty Name'],
                s_row['Date'],
                s_row['Day'],
                s_row['Time']
            ]
            for c_idx, val in enumerate(row_data, start=1):
                cell = ws.cell(row=session_row_idx, column=c_idx, value=val)
                cell.font = font_regular_11
                cell.border = thin_border
                if c_idx in [1, 4, 6, 7, 8]:
                    cell.alignment = align_center
                else:
                    cell.alignment = align_left
            session_row_idx += 1

        if m_idx < len(ld_clean_cur):
            ws.row_breaks.append(openpyxl.worksheet.pagebreak.Break(id=session_row_idx))
            start_idx = session_row_idx + 2
        else:
            start_idx = session_row_idx

    # Dynamic column widths adjustment
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # Repeating Header/Footer config
    ws.print_title_rows = '15:17'
    print_area_start = 15 if start_idx >= 15 else 1
    ws.print_area = f'A{print_area_start}:H{max(start_idx, print_area_start)}'

    ws.oddHeader.left.text = (
        '&"Calibri,Regular"&8Delivery Mode and Location:\n'
        "1. Sync  –  Delivered through MS Teams\n"
        "2. Async (Self Paced) – Support through LMS\n"
        "3. CL   –  Lithan Academy Campus"
    )

    image_path = input_dir / "Lithan_C2S.png"
    if image_path.is_file():
        img = openpyxl.drawing.image.Image(image_path)
        ws.oddHeader.right.image = img

    ws.oddFooter.left.text = (
        '&"Calibri,Regular"&8Session Types :\n'
        "EL - E-Learning; FC - Flipped Class; MS - Mentoring Support\n"
        "AS - Assignment; PM - Project Mentoring; PI - Project Implementation\n"
        "SA - Summative Assessment"
    )
    ws.oddFooter.right.text = '&"Calibri,Regular"&8Page &P of &N'

    wb.save(output_path)


def build_schedule_frame(
    all_sessions: list[dict[str, Any]],
    soc: pd.Timestamp,
    eoc: pd.Timestamp,
    holiday_set: frozenset[pd.Timestamp],
    sync_allowed_days: list[int],
    async_allowed_days: list[int],
    weekday_timing: str,
    weekend_timing: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    scheduled_rows = []
    date_tracker = {}
    current_benchmark_date = soc
    last_assigned_date = soc

    for s in all_sessions:
        s_type = s['Session Type']
        s_mode = 'Async' if s_type in ['EL', 'PI', 'AP'] else 'Sync'
        s_dur = s['Duration Hrs']

        if s_type == 'SB' and len(scheduled_rows) > 0:
            assigned_date = last_assigned_date
        else:
            assigned_date = find_valid_date(
                current_benchmark_date,
                s_mode,
                s_type,
                date_tracker,
                holiday_set,
                sync_allowed_days,
                async_allowed_days,
            )

        if assigned_date not in date_tracker:
            date_tracker[assigned_date] = {'Sync': 0, 'Async': 0, 'types': set()}

        date_tracker[assigned_date][s_mode] += 1
        date_tracker[assigned_date]['types'].add(s_type)

        current_benchmark_date = assigned_date
        last_assigned_date = assigned_date

        day_name = assigned_date.strftime('%A')
        within_range = 'Yes' if assigned_date <= eoc else 'No'
        remarks = '' if assigned_date <= eoc else 'notfeasible'

        if s_mode == 'Async':
            start_hour = 6
            end_hour = start_hour + int(np.ceil(s_dur))
            time_slot = f"{start_hour:02d}:00 - {end_hour:02d}:00"
        else:
            time_slot = weekend_timing if assigned_date.weekday() == 5 else weekday_timing

        scheduled_rows.append({
            'Session No': s['Session No'],
            'Session Id': f"{s['Session Code']}",
            'Module Code': s.get('Module Code'),
            'Session Type - Mode': f"{s['Session Mode']}",
            'Session Details': s['Session Details'],
            'Duration Hrs': s['Duration Hrs'],
            'Faculty Name': s['Faculty Name'],
            'Date': assigned_date.strftime('%d-%b-%Y'),
            'Day': day_name,
            'Time': time_slot,
            'SMS Class Type': s['SMS Class Type'],
            'Within Range': within_range,
            'Remarks': remarks
        })

    schedule_df = pd.DataFrame(
        scheduled_rows,
        columns=(
            "Session No",
            "Session Id",
            "Module Code",
            "Session Type - Mode",
            "Session Details",
            "Duration Hrs",
            "Faculty Name",
            "Date",
            "Day",
            "Time",
            "SMS Class Type",
            "Within Range",
            "Remarks",
        ),
    )
    temp_sched = schedule_df.copy()
    temp_sched['Parsed_Date'] = pd.to_datetime(temp_sched['Date'], format='%d-%b-%Y')
    temp_sched['Module_Prefix'] = [
        module_code
        if isinstance(module_code, str) and module_code.strip()
        else session_module_prefix(session_code)
        for module_code, session_code in zip(
            temp_sched["Module Code"],
            temp_sched["Session Id"],
        )
    ]

    return schedule_df, temp_sched


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate formatted course schedule workbooks.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--template-dir", type=Path, default=DEFAULT_TEMPLATE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)

    requests_file = args.input_dir / "course_soc_requests.csv"
    if not requests_file.is_file():
        parser.error(f"course requests file not found: {requests_file}")

    try:
        courses_df = pd.read_csv(requests_file)
        validate_columns(
            courses_df,
            (
                "course_name",
                "soc_date",
                "duration_in_months",
                "sync_session_days",
                "async_session_days",
                "weekday_timing",
                "weekend_timing",
            ),
            "Course requests CSV",
        )
        if courses_df.empty:
            parser.error(f"No course requests found in {requests_file}.")
        holiday_set = load_holidays(args.input_dir)
    except (
        OSError,
        ValueError,
        KeyError,
        BadZipFile,
        InvalidFileException,
    ) as error:
        parser.error(f"Could not prepare course schedules: {error}")

    print(f"Found {len(courses_df)} entries in {requests_file.name} to process.")
    failures = 0
    for _, course_row in courses_df.iterrows():
        try:
            process_course(
                course_row,
                holiday_set,
                args.template_dir,
                args.input_dir,
                args.output_dir,
            )
        except (
            OSError,
            ValueError,
            KeyError,
            BadZipFile,
            InvalidFileException,
        ) as error:
            course_name = course_row.get("course_name", "<unknown>")
            print(f"ERROR: {course_name}: {error}", file=sys.stderr)
            failures += 1

    if failures:
        print(
            f"Completed with {failures} failed course request(s); "
            f"{len(courses_df) - failures} succeeded.",
            file=sys.stderr,
        )
        return 1

    print(f"Successfully processed all {len(courses_df)} course request(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
