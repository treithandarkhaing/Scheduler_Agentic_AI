"""CSV template definitions matching Batch Scheduler and 04. PFSWD-Aug 26-V2.xlsx schemas."""
from __future__ import annotations

import csv
import io

TEMPLATES: dict[str, tuple[str, list[str], list[list[str]]]] = {
    "course_requests": (
        "course_soc_requests_template.csv",
        [
            "course_name", "soc_date", "day", "duration_in_months", "duration_in_days",
            "mode", "schedule_type", "sync_session_days", "async_session_days",
            "weekday_timing", "weekend_timing",
            "Instructor Observation", "Mentor Observation", "Assessor Observation",
            "Observer 1", "Observer Email 1", "Observer 2", "Observer Email 2",
        ],
        [
            [
                "PDDS-FT", "15-Feb-27", "Mon", "5", "",
                "Full-Time", "Weekdays", "Mon, Tue, Thu, Fri, Sat", "Mon, Tue, Wed, Thu, Fri, Sat",
                "19:00 - 20:00", "14:00 - 17:00",
                "1", "4", "1",
                "Jeyashree", "jeyashree@lithan.com", "Chandra", "chandrashekhar.k@educlaas.com",
            ],
        ],
    ),
    "module_requests": (
        "module_soc_requests_template.csv",
        ["module_code", "soc_date", "Day", "schedule_type", "duration_in_days"],
        [
            ["CLAS-DSSC-AID", "12-Feb-2027", "Fri", "Weekends", "14"],
        ],
    ),
    "modules": (
        "qualification_modules_template.csv",
        [
            "module_order", "module_code", "module_name", "duration_days",
            "el_hours", "fc_hours", "as_hours", "pp_hours", "pi_hours", "ap_hours", "sa_hours",
        ],
        [
            ["1", "PDWD-FED", "User Interface Design (Bundled) (SF)", "15", "6", "9", "9", "6", "10", "40", "0.5"],
        ],
    ),
    "topics": (
        "topics_master_template.csv",
        [
            "module_code", "session_order", "session_day", "session_code",
            "session_type", "delivery_mode", "topic_details", "duration_hours", "faculty_role",
        ],
        [
            ["PDWD-FED", "1", "1", "PDWD-FED-EL01", "EL", "KN-Async", "Website builders, CMS, Web Development Process", "2", "NA"],
        ],
    ),
    "holidays": (
        "holidays_template.csv",
        ["Date", "Public Holiday", "Country"],
        [
            ["2027-01-01", "New Year's Day", "SG"],
        ],
    ),
    "faculty": (
        "faculty_directory_template.csv",
        ["name", "role", "email", "active"],
        [
            ["Dr. Alex Tan", "Lecturer", "alex.tan@lithan.com", "true"],
            ["Priya Nair", "Mentor", "priya.nair@lithan.com", "true"],
        ],
    ),
}


def build_template_csv(template_type: str) -> tuple[str, str]:
    """Return (filename, csv_content) for the requested template type."""
    if template_type not in TEMPLATES:
        raise KeyError(f"Unknown template type '{template_type}'. Valid types: {', '.join(sorted(TEMPLATES))}")
    filename, headers, sample_rows = TEMPLATES[template_type]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(sample_rows)
    return filename, buf.getvalue()
