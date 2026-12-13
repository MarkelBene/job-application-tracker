"""Made-up applications, to try the spreadsheet without Gmail or an API key.

`job-tracker demo` writes them to data/demo.xlsx. The README screenshot is made from
them too, so no real person's job search ends up on GitHub. All companies are fictional.
"""

from datetime import date, timedelta

from job_application_tracker.models import Application, Status

A, S, I, O, R = Status.APPLIED, Status.ASSESSMENT, Status.INTERVIEW, Status.OFFER, Status.REJECTED

# (company, role, status, applied N days ago, last contact N days ago, emails,
#  next step, deadline in N days)
ROWS = [
    ("Northwind Labs", "Associate Product Manager", I, 26, 1, 4, "Book a slot for the final interview", 4),
    ("Kestrel Pay", "Product Analyst Intern", S, 9, 2, 2, "Complete the online case study", 5),
    ("Lantern Learning", "Junior Product Manager", A, 3, 3, 1, None, None),
    ("Vela Analytics", "Product Manager Intern (m/f/d)", A, 4, 4, 1, None, None),
    ("Copperleaf", "Graduate Product Programme", S, 15, 5, 3, "Record the video interview", 9),
    ("Helix Bio", "Digital Product Intern", A, 6, 6, 1, None, None),
    ("Brightline Health", "Product Owner Graduate", O, 41, 7, 6, "Reply to the offer", 7),
    ("Saffron Retail", "UX Research Intern", A, 8, 8, 1, None, None),
    ("Quillstack", "Product Operations Intern", A, 12, 12, 1, None, None),
    ("Orbital Foods", "Associate Product Manager", A, 17, 17, 2, None, None),
    ("Atlas Mobility", "Product Manager, New Grad", I, 30, 18, 3, None, None),
    ("Nimbus Cloud", "Technical Product Intern", A, 22, 22, 1, None, None),
    ("Riverbend Media", "Product Designer", A, 34, 34, 1, None, None),
    ("Pebble Insurance", "Product Analyst", A, 39, 39, 1, None, None),
    ("Granite Logistics", "Product Intern", A, 47, 47, 1, None, None),
    ("Solace Health", "Junior Product Owner", A, 55, 55, 1, None, None),
    ("Fernway Travel", "Product Manager Intern", R, 5, 1, 2, None, None),
    ("Cobalt Games", "Associate Product Manager", R, 13, 6, 2, None, None),
    ("Meridian Bank", "Graduate Programme - Product", R, 20, 11, 3, None, None),
    ("Tidewater Energy", "Product Strategy Intern", R, 24, 16, 2, None, None),
    ("Wildflower Studio", "UX/UI Designer", R, 31, 25, 2, None, None),
    ("Juniper Health", "Product Analyst Intern", R, 36, 30, 2, None, None),
    ("Lumen Robotics", "Product Manager Intern", R, 44, 37, 3, None, None),
    ("Harbor & Pine", "Junior Product Manager", R, 52, 45, 2, None, None),
    ("Kestrel Pay", "Growth Product Intern", R, 60, 51, 2, None, None),
]  # fmt: skip


def demo_applications(today: date | None = None) -> list[Application]:
    """The demo rows, with dates counted back from `today` so they always look current."""
    today = today or date.today()
    applications = []
    for i, (company, role, status, applied, last, emails, step, due) in enumerate(ROWS, 1):
        applications.append(
            Application(
                id=i,
                company=company,
                role=role,
                status=status,
                applied_on=today - timedelta(days=applied),
                first_contact=today - timedelta(days=applied),
                last_update=today - timedelta(days=last),
                next_step=step,
                deadline=today + timedelta(days=due) if due is not None else None,
                email_ids=[f"demo-{i}-{n}" for n in range(emails)],
                job_ref=f"R{4100 + i * 37}" if i % 3 == 0 else None,
            )
        )
    return applications
