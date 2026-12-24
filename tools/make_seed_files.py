"""Generate the dummy seed files used by the app.

Run from the backend folder:  uv run python ../tools/make_seed_files.py

Creates (overwriting):
  seed/employees.xlsx        40 fictional Northwind Labs employees
  seed/holidays_2027.xlsx    Northwind's 2027 holiday list (dummy; festival dates approximate)
  seed/job_description.pdf   Job description used by resume screening

The policy PDF and the 5 resumes in seed/ were downloaded from public sample
sources (see seed/SOURCES.md); this script does not touch them.
"""

from datetime import date
from pathlib import Path

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed"
DOMAIN = "northwindlabs.example"

# code, name, role, department, designation, manager_code, joined, phone, status
EMPLOYEES = [
    ("NW001", "Ananya Rao", "Manager", "Leadership", "Chief Executive Officer", "", date(2018, 4, 2), "+91 98450 10001", "Active"),
    ("NW002", "Priya Sharma", "HR Admin", "Human Resources", "HR Manager", "NW001", date(2019, 6, 10), "+91 98450 10002", "Active"),
    ("NW003", "Rohan Mehta", "HR Admin", "Human Resources", "HR Executive", "NW002", date(2022, 1, 17), "+91 98450 10003", "Active"),
    ("NW004", "Vikram Iyer", "Manager", "Engineering", "Engineering Manager", "NW001", date(2019, 8, 1), "+91 98450 10004", "Active"),
    ("NW005", "Meera Joshi", "Manager", "Design", "Design Lead", "NW001", date(2020, 2, 3), "+91 98450 10005", "Active"),
    ("NW006", "Arjun Kapoor", "Manager", "Sales", "Sales Manager", "NW001", date(2020, 9, 14), "+91 98450 10006", "Active"),
    ("NW007", "Neha Gupta", "Manager", "Finance & Operations", "Finance Manager", "NW001", date(2019, 11, 25), "+91 98450 10007", "Active"),
    ("NW008", "Sanjay Pillai", "Manager", "Customer Support", "Support Lead", "NW006", date(2021, 3, 8), "+91 98450 10008", "Active"),
    # Engineering (reports to Vikram Iyer)
    ("NW009", "Aditya Kumar", "Employee", "Engineering", "Senior Software Engineer", "NW004", date(2020, 7, 6), "+91 98450 10009", "Active"),
    ("NW010", "Ishita Banerjee", "Employee", "Engineering", "Software Engineer", "NW004", date(2021, 10, 4), "+91 98450 10010", "Active"),
    ("NW011", "Karthik Reddy", "Employee", "Engineering", "Software Engineer", "NW004", date(2022, 5, 16), "+91 98450 10011", "Active"),
    ("NW012", "Sneha Kulkarni", "Employee", "Engineering", "QA Engineer", "NW004", date(2022, 8, 22), "+91 98450 10012", "Active"),
    ("NW013", "Rahul Verma", "Employee", "Engineering", "DevOps Engineer", "NW004", date(2023, 1, 9), "+91 98450 10013", "Active"),
    ("NW014", "Pooja Desai", "Employee", "Engineering", "Software Engineer", "NW004", date(2023, 6, 12), "+91 98450 10014", "Active"),
    ("NW015", "Nikhil Saxena", "Employee", "Engineering", "Software Engineer", "NW004", date(2024, 2, 5), "+91 98450 10015", "Active"),
    ("NW016", "Divya Menon", "Employee", "Engineering", "Data Engineer", "NW004", date(2024, 9, 2), "+91 98450 10016", "Active"),
    ("NW017", "Amit Chauhan", "Employee", "Engineering", "Software Engineer", "NW004", date(2026, 3, 15), "+91 98450 10017", "Active"),
    ("NW018", "Tanvi Agarwal", "Employee", "Engineering", "Software Engineer", "NW004", date(2026, 3, 16), "+91 98450 10018", "Active"),
    ("NW019", "Harsh Malhotra", "Employee", "Engineering", "Associate Engineer", "NW004", date(2026, 7, 1), "+91 98450 10019", "Active"),
    ("NW020", "Riya Sen", "Employee", "Engineering", "Associate Engineer", "NW004", date(2026, 8, 20), "+91 98450 10020", "Active"),
    # Design (reports to Meera Joshi)
    ("NW021", "Farhan Qureshi", "Employee", "Design", "Senior Product Designer", "NW005", date(2021, 4, 19), "+91 98450 10021", "Active"),
    ("NW022", "Lavanya Krishnan", "Employee", "Design", "Product Designer", "NW005", date(2022, 11, 7), "+91 98450 10022", "Active"),
    ("NW023", "Gaurav Bhatia", "Employee", "Design", "UX Researcher", "NW005", date(2023, 3, 20), "+91 98450 10023", "Active"),
    ("NW024", "Shreya Ghosh", "Employee", "Design", "Visual Designer", "NW005", date(2024, 7, 15), "+91 98450 10024", "Active"),
    ("NW025", "Manish Tiwari", "Employee", "Design", "Product Designer", "NW005", date(2026, 12, 16), "+91 98450 10025", "Active"),
    # Sales (reports to Arjun Kapoor)
    ("NW026", "Kabir Singh", "Employee", "Sales", "Account Executive", "NW006", date(2021, 1, 11), "+91 98450 10026", "Active"),
    ("NW027", "Aisha Khan", "Employee", "Sales", "Account Executive", "NW006", date(2022, 4, 4), "+91 98450 10027", "Active"),
    ("NW028", "Deepak Yadav", "Employee", "Sales", "Sales Development Rep", "NW006", date(2023, 9, 18), "+91 98450 10028", "Active"),
    ("NW029", "Simran Kaur", "Employee", "Sales", "Sales Development Rep", "NW006", date(2024, 1, 22), "+91 98450 10029", "Active"),
    ("NW030", "Varun Bhatt", "Employee", "Sales", "Account Executive", "NW006", date(2023, 5, 2), "+91 98450 10030", "Inactive"),
    # Finance & Operations (reports to Neha Gupta)
    ("NW031", "Rakesh Jain", "Employee", "Finance & Operations", "Accountant", "NW007", date(2020, 12, 1), "+91 98450 10031", "Active"),
    ("NW032", "Nandini Rao", "Employee", "Finance & Operations", "Operations Executive", "NW007", date(2022, 6, 27), "+91 98450 10032", "Active"),
    ("NW033", "Suresh Patil", "Employee", "Finance & Operations", "Office Administrator", "NW007", date(2021, 8, 16), "+91 98450 10033", "Active"),
    ("NW034", "Zoya Mirza", "Employee", "Finance & Operations", "Payroll Specialist", "NW007", date(2025, 4, 7), "+91 98450 10034", "Active"),
    # Customer Support (reports to Sanjay Pillai)
    ("NW035", "Anil Thomas", "Employee", "Customer Support", "Support Specialist", "NW008", date(2021, 9, 6), "+91 98450 10035", "Active"),
    ("NW036", "Bhavna Shetty", "Employee", "Customer Support", "Support Specialist", "NW008", date(2022, 10, 10), "+91 98450 10036", "Active"),
    ("NW037", "Chirag Shah", "Employee", "Customer Support", "Support Specialist", "NW008", date(2023, 12, 4), "+91 98450 10037", "Active"),
    ("NW038", "Esha Arora", "Employee", "Customer Support", "Support Specialist", "NW008", date(2025, 2, 17), "+91 98450 10038", "Active"),
    ("NW039", "Mohit Rawat", "Employee", "Customer Support", "Support Specialist", "NW008", date(2025, 11, 3), "+91 98450 10039", "Active"),
    # Human Resources (reports to Priya Sharma)
    ("NW040", "Kriti Malhotra", "Employee", "Human Resources", "HR Coordinator", "NW002", date(2024, 5, 13), "+91 98450 10040", "Active"),
]

# Dummy 2027 holiday list. Fixed-date holidays are exact; festival dates are
# approximate because they follow lunar calendars. Four fall on a weekend on
# purpose (1 May, 15 Aug, 2 Oct, 25 Dec) - they must not change any leave count.
HOLIDAYS_2027 = [
    (date(2027, 1, 1), "New Year's Day"),
    (date(2027, 1, 26), "Republic Day"),
    (date(2027, 3, 10), "Id-ul-Fitr"),
    (date(2027, 3, 22), "Holi"),
    (date(2027, 3, 26), "Good Friday"),
    (date(2027, 5, 1), "Labour Day"),
    (date(2027, 8, 15), "Independence Day"),
    (date(2027, 10, 2), "Gandhi Jayanti"),
    (date(2027, 10, 29), "Diwali"),
    (date(2027, 12, 25), "Christmas Day"),
]


def email_for(name: str) -> str:
    return name.lower().replace(" ", ".") + "@" + DOMAIN


def style_header(ws, widths):
    fill = PatternFill("solid", fgColor="1F3A5F")
    for i, width in enumerate(widths, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A2"


def make_employees():
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    headers = ["Employee Code", "Full Name", "Email", "Role", "Department", "Designation",
               "Manager Code", "Date of Joining", "Phone", "Status"]
    ws.append(headers)
    for code, name, role, dept, desig, mgr, joined, phone, status in EMPLOYEES:
        ws.append([code, name, email_for(name), role, dept, desig, mgr or None, joined, phone, status])
    for row in ws.iter_rows(min_row=2, min_col=8, max_col=8):
        for cell in row:
            cell.number_format = "yyyy-mm-dd"
    style_header(ws, [15, 22, 40, 12, 22, 28, 15, 16, 18, 10])
    role_dv = DataValidation(type="list", formula1='"HR Admin,Manager,Employee"', allow_blank=False)
    status_dv = DataValidation(type="list", formula1='"Active,Inactive"', allow_blank=True)
    ws.add_data_validation(role_dv)
    ws.add_data_validation(status_dv)
    role_dv.add("D2:D500")
    status_dv.add("J2:J500")

    notes = wb.create_sheet("Read me")
    for line in [
        "Northwind Labs employee file (fictional data).",
        "One row per person. Employee Code and Email must be unique.",
        "Role: HR Admin, Manager or Employee.",
        "Manager Code: the code of this person's direct manager (blank for the CEO). Managers must have role Manager or HR Admin.",
        "Date of Joining: a real date cell, or text as YYYY-MM-DD or DD-MM-YYYY.",
        "Status: Active or Inactive. Inactive people cannot log in; their history stays.",
        "HR admins can upload an edited copy of this file in the portal: Admin > Data import.",
    ]:
        notes.append([line])
    notes.column_dimensions["A"].width = 120
    out = SEED / "employees.xlsx"
    wb.save(out)
    print("wrote", out)


def make_holidays():
    wb = Workbook()
    ws = wb.active
    ws.title = "Holidays 2027"
    ws.append(["Date", "Holiday", "Day"])
    for d, name in HOLIDAYS_2027:
        ws.append([d, name, d.strftime("%A")])
    for row in ws.iter_rows(min_row=2, max_col=1):
        for cell in row:
            cell.number_format = "yyyy-mm-dd"
    style_header(ws, [14, 26, 12])
    out = SEED / "holidays_2027.xlsx"
    wb.save(out)
    print("wrote", out)


JD_TEXT = [
    ("h1", "Northwind Labs - Job Description"),
    ("h2", "Backend Software Engineer (Python)"),
    ("p", "Location: Bengaluru, India (hybrid, 3 days a week in office)"),
    ("p", "Team: Engineering - reports to the Engineering Manager"),
    ("p", "Employment type: Full-time"),
    ("h3", "About the role"),
    ("p", "Northwind Labs is a 40-person company building internal tools for small businesses. "
          "We are hiring a backend engineer to design, build and run the APIs behind our products. "
          "You will work closely with our frontend and design teams and own features from design to production."),
    ("h3", "What you will do"),
    ("li", "Design and build REST APIs and background jobs."),
    ("li", "Model data and write efficient SQL for relational databases."),
    ("li", "Write automated tests and review code written by teammates."),
    ("li", "Deploy and operate services on a cloud platform."),
    ("li", "Work with frontend engineers to integrate APIs into web applications."),
    ("h3", "Requirements"),
    ("li", "Bachelor's degree in Computer Science, Computer Engineering or a related field."),
    ("li", "3+ years of professional software development experience."),
    ("li", "Strong programming skills in Python."),
    ("li", "Experience designing and building REST APIs."),
    ("li", "Hands-on experience with a relational database such as PostgreSQL or MySQL, including writing SQL."),
    ("li", "Experience writing automated tests (unit or integration tests)."),
    ("li", "Experience deploying applications on a cloud platform such as AWS, GCP or Azure."),
    ("li", "Working knowledge of Git or another version control system."),
    ("h3", "Nice to have"),
    ("li", "Experience with Docker or other container tools."),
    ("li", "Experience with CI/CD tools such as Jenkins or GitHub Actions."),
    ("li", "Frontend experience with React or another JavaScript framework."),
    ("li", "Experience leading a small team or mentoring other engineers."),
    ("h3", "How to apply"),
    ("p", "Send your resume to the Northwind Labs HR team. Shortlisted candidates will have a technical "
          "interview and a short take-home exercise."),
]


def make_jd():
    pdf = FPDF(format="A4")
    pdf.set_margins(20, 20, 20)
    pdf.add_page()
    for kind, text in JD_TEXT:
        if kind == "h1":
            pdf.set_font("Helvetica", "B", 18)
            pdf.multi_cell(0, 10, text, new_x="LMARGIN", new_y="NEXT")
        elif kind == "h2":
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(0, 9, text, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        elif kind == "h3":
            pdf.ln(3)
            pdf.set_font("Helvetica", "B", 12)
            pdf.multi_cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")
        elif kind == "li":
            pdf.set_font("Helvetica", "", 11)
            pdf.multi_cell(0, 6, "- " + text, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Helvetica", "", 11)
            pdf.multi_cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")
    out = SEED / "job_description.pdf"
    pdf.output(str(out))
    print("wrote", out)


if __name__ == "__main__":
    SEED.mkdir(exist_ok=True)
    make_employees()
    make_holidays()
    make_jd()
