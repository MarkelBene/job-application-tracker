"""The demo must always work: it's the first thing a new user tries."""

from datetime import date

from openpyxl import load_workbook

from job_application_tracker.cli import main
from job_application_tracker.demo import demo_applications
from job_application_tracker.models import Status


def test_demo_data_shows_every_status_and_stays_current():
    apps = demo_applications(date(2027, 3, 1))
    assert {a.status for a in apps} == set(Status)
    assert max(a.last_update for a in apps) <= date(2027, 3, 1)
    assert all(a.deadline > date(2027, 3, 1) for a in apps if a.deadline)  # always upcoming


def test_demo_command_writes_a_spreadsheet(tmp_path, capsys):
    out = tmp_path / "demo.xlsx"
    assert main(["demo", "--out", str(out)]) == 0
    sheet = load_workbook(out)["Tracker"]
    assert sheet["A1"].value == "JOB APPLICATION TRACKER"
    assert "made-up applications" in capsys.readouterr().out
