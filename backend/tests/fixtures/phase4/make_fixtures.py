"""Generate the Phase 4 SYNTHETIC test fixtures (clearly labeled test data).

Run once:  python tests/fixtures/phase4/make_fixtures.py
Outputs: attendance_policy_fixture.pdf, leave_policy_fixture.docx,
payroll_contacts_fixture.md, attendance_fixture.xlsx, attendance_fixture.csv
"""
from __future__ import annotations

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent

ATTENDANCE_SECTIONS = [
    ("Clock-In Requirements",
     "TEST FIXTURE - SYNTHETIC DOCUMENT FOR PHASE 4 TESTS. "
     "All security guards must clock in at least 15 minutes before the start "
     "of their scheduled shift. Clock-in is recorded at the site gate using "
     "the guard's badge. Guards who arrive after the shift start time are "
     "recorded as late for that shift."),
    ("Late Arrival and Warnings",
     "A guard who is late more than 3 times in a calendar month will receive "
     "a written warning from the operations manager. A second written warning "
     "within six months may lead to suspension of duty for up to three days."),
    ("Shift Swap Rules",
     "Guards may swap a shift only with a guard of the same grade, and the "
     "swap must be approved by the duty supervisor at least 24 hours before "
     "the shift begins. Unapproved swaps are treated as absence."),
]

LEAVE_SECTIONS = [
    ("Annual Leave",
     "TEST FIXTURE - SYNTHETIC DOCUMENT FOR PHASE 4 TESTS. "
     "Every employee is entitled to 14 days of paid annual leave per year. "
     "Annual leave must be requested at least two weeks in advance through "
     "the HR portal."),
    ("Sick Leave",
     "Employees are entitled to 10 days of sick leave per year. A medical "
     "certificate is required for sick leave of more than two consecutive "
     "days."),
    ("Leave Approval",
     "Leave requests are approved by the employee's direct supervisor and "
     "then confirmed by HR. Leave is not considered approved until HR "
     "confirmation is issued."),
]

PAYROLL_MD = """# Payroll Escalation Contacts (TEST FIXTURE - SYNTHETIC)

This is a synthetic test document. All names and numbers are fictional.

## Escalation Contact

For payroll discrepancies, escalate to Zara Testerman, Payroll Lead.
Phone: +971-555-0134 (fictional test number).
Escalation hours are Sunday to Thursday, 9am to 5pm.
"""

ROWS = [
    # date, guard_name, site, status, hours
    ("2026-10-01", "Guard One", "Acme Tower", "present", 12),
    ("2026-10-01", "Guard Two", "Acme Tower", "present", 12),
    ("2026-10-01", "Guard Three", "Harbor Mall", "late", 11),
    ("2026-10-02", "Guard One", "Acme Tower", "present", 12),
    ("2026-10-02", "Guard Two", "Acme Tower", "absent", 0),
    ("2026-10-02", "Guard Three", "Harbor Mall", "present", 12),
    ("2026-10-03", "Guard One", "Harbor Mall", "present", 12),
    ("2026-10-03", "Guard Two", "Acme Tower", "present", 12),
    ("2026-10-03", "Guard Three", "Harbor Mall", "present", None),
    ("2026-10-04", "Guard One", "Acme Tower", "late", 11),
    ("2026-10-04", "Guard Two", "Harbor Mall", "present", 12),
    ("2026-10-04", "Guard Three", "Harbor Mall", "present", 12),
]


def make_pdf() -> None:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 16)
    pdf.cell(0, 10, "Attendance Policy (Test Fixture)", new_x="LMARGIN", new_y="NEXT")
    for title, body in ATTENDANCE_SECTIONS:
        pdf.set_font("helvetica", "B", 13)
        pdf.cell(0, 9, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 11)
        pdf.multi_cell(0, 6, body)
        pdf.ln(3)
    pdf.output(str(HERE / "attendance_policy_fixture.pdf"))


def make_docx() -> None:
    import docx

    doc = docx.Document()
    doc.add_heading("Leave Policy (Test Fixture)", level=0)
    for title, body in LEAVE_SECTIONS:
        doc.add_heading(title, level=1)
        doc.add_paragraph(body)
    doc.save(str(HERE / "leave_policy_fixture.docx"))


def make_sheets() -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Attendance"
    ws.append(["date", "guard_name", "site", "status", "hours"])
    for row in ROWS:
        ws.append(list(row))
    wb.save(str(HERE / "attendance_fixture.xlsx"))
    with open(HERE / "attendance_fixture.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "guard_name", "site", "status", "hours"])
        w.writerows(["" if c is None else c for c in row] for row in ROWS)


if __name__ == "__main__":
    make_pdf()
    make_docx()
    (HERE / "payroll_contacts_fixture.md").write_text(PAYROLL_MD, encoding="utf-8")
    make_sheets()
    print("fixtures written to", HERE)
