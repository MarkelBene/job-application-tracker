"""Tests for the .xlsx export: open the written file again and check what Excel would see."""

from collections import Counter
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from job_application_tracker.export import (
    COLUMNS,
    FIRST_ROW,
    HEADER_ROW,
    STATUS_STYLE,
    THEMES,
    median_days_to_rejection,
    sort_for_sheet,
    weekly_counts,
    write_xlsx,
)
from job_application_tracker.models import Application, Status

TODAY = date(2026, 12, 13)  # a Sunday


def app(id, company, status, days_ago, **extra):
    return Application(
        id=id, company=company, role="Product Intern", status=status,
        last_update=TODAY - timedelta(days=days_ago), email_ids=["m"] * id, **extra,
    )  # fmt: skip


APPS = [
    app(1, "Old Rejection", Status.REJECTED, 4, applied_on=date(2026, 11, 30)),
    app(2, "Gone Quiet", Status.APPLIED, 40, applied_on=date(2026, 11, 3)),
    app(3, "Test Due", Status.ASSESSMENT, 8, next_step="Online test", deadline=date(2026, 12, 20),
        first_contact=date(2026, 12, 1)),
    app(4, "Offer Co", Status.OFFER, 10),  # no dates known: left out of the weekly chart
]  # fmt: skip
LAST = FIRST_ROW + len(APPS) - 1


@pytest.fixture
def workbook(tmp_path):
    path = tmp_path / "out" / "applications.xlsx"  # folder doesn't exist yet: created
    write_xlsx(APPS, path, generated_on=TODAY)
    return load_workbook(path)


@pytest.fixture
def sheet(workbook):
    return workbook["Tracker"]


def table_rows(sheet):
    """The table as {company: {column name: cell}}."""
    names = [name for name, _ in COLUMNS]
    rows = sheet.iter_rows(min_row=FIRST_ROW, max_row=sheet.max_row, max_col=len(names))
    return {row[0].value: dict(zip(names, row)) for row in rows}


# --- Numbers for the dashboard (pure functions) -------------------------------------


def test_rejections_go_last_and_the_rest_newest_first():
    order = [a.company for a in sort_for_sheet(APPS)]
    assert order == ["Test Due", "Offer Co", "Gone Quiet", "Old Rejection"]


def test_weekly_counts_include_empty_weeks_and_use_the_status_today():
    weeks = weekly_counts(APPS, TODAY)
    assert [monday for monday, _ in weeks] == [
        date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23),
        date(2026, 11, 30), date(2026, 12, 7),
    ]  # fmt: skip
    assert weeks[0][1] == Counter({Status.APPLIED: 1})
    assert weeks[1][1] == Counter()  # a week without applications still shows
    assert weeks[4][1] == Counter({Status.REJECTED: 1, Status.ASSESSMENT: 1})  # first_contact used


def test_weekly_counts_without_dates_is_empty():
    assert weekly_counts([app(1, "X", Status.APPLIED, 1)], TODAY) == []


def test_median_days_to_rejection():
    rejections = [
        app(1, "A", Status.REJECTED, 0, applied_on=TODAY - timedelta(days=d)) for d in (3, 7, 20)
    ]
    assert median_days_to_rejection(rejections + [APPS[1]]) == 7  # only rejections count
    assert median_days_to_rejection([APPS[1]]) is None


# --- Layout --------------------------------------------------------------------------


def test_dashboard_on_top_of_one_visible_sheet(workbook, sheet):
    assert sheet["A1"].value == "JOB APPLICATION TRACKER"
    assert [c.value for c in sheet[HEADER_ROW]] == [name for name, _ in COLUMNS]
    assert sheet.max_row == LAST
    assert workbook["Chart data"].sheet_state == "hidden"


def test_two_charts_and_live_pipeline_counts(workbook, sheet):
    assert len(sheet._charts) == 2
    data = workbook["Chart data"]
    assert data["A2"].value == "Applied"
    assert data["B2"].value == f'=COUNTIF(Tracker!$C${FIRST_ROW}:$C${LAST},"Applied")'


def test_weekly_chart_only_has_statuses_that_occur(workbook):
    data = workbook["Chart data"]
    headers = [data.cell(row=1, column=c).value for c in range(5, 10)]
    assert headers == [
        "Applied",
        "Assessment",
        "Rejected",
        None,
        None,
    ]  # no interviews/offers dated
    assert data["D2"].value == "2 Nov"


def test_cards(sheet):
    assert [sheet[f"H{r}"].value for r in (4, 6, 8, 10)] == [
        "Total applications", "Response rate", "Quiet for 30+ days", "Median days to a rejection",
    ]  # fmt: skip
    assert sheet["H5"].value == f"=COUNTA($A${FIRST_ROW}:$A${LAST})"
    assert sheet["H7"].number_format == "0%"
    assert '">=30"' in sheet["H9"].value
    assert sheet["H11"].value == 9  # the one rejection: 30 Nov -> 9 Dec


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_colours_the_frame(tmp_path, theme):
    path = tmp_path / f"{theme}.xlsx"
    write_xlsx(APPS, path, generated_on=TODAY, theme=theme)
    sheet = load_workbook(path)["Tracker"]
    assert sheet["A1"].fill.fgColor.rgb.endswith(THEMES[theme].banner)
    assert sheet[f"A{HEADER_ROW}"].fill.fgColor.rgb.endswith(THEMES[theme].header)


# --- The table -----------------------------------------------------------------------


def test_row_values(sheet):
    row = table_rows(sheet)["Test Due"]
    assert row["Status"].value == "Assessment"
    assert row["Deadline"].value.date() == date(2026, 12, 20)  # a real date, not text
    assert row["Deadline"].number_format == "d mmm yyyy"
    assert row["Emails"].value == 3


def test_days_since_last_contact_is_a_live_formula(sheet):
    assert sheet[f"F{FIRST_ROW}"].value == f"=TODAY()-E{FIRST_ROW}"  # E = Last contact


def test_status_colours_and_struck_through_rejections(sheet):
    rows = table_rows(sheet)
    offer = rows["Offer Co"]["Status"]
    assert offer.fill.fgColor.rgb.endswith(STATUS_STYLE[Status.OFFER].fill)
    assert offer.font.color.rgb.endswith(STATUS_STYLE[Status.OFFER].text)
    assert rows["Old Rejection"]["Company"].font.strike
    assert not rows["Test Due"]["Company"].font.strike


def test_table_has_filters_and_a_live_quiet_rule(sheet):
    assert sheet.tables["Applications"].ref == f"A{HEADER_ROW}:J{LAST}"
    [quiet] = [r for cf in sheet.conditional_formatting if str(cf.sqref) == f"F{FIRST_ROW}:F{LAST}"
               for r in cf.rules]  # fmt: skip
    assert quiet.formula[0].endswith(">=30)")


def test_passed_deadline_rule_compares_with_today(sheet):
    [rule] = [r for cf in sheet.conditional_formatting if str(cf.sqref) == f"G{FIRST_ROW}:H{LAST}"
              for r in cf.rules]  # fmt: skip
    assert rule.formula == [f'AND($H{FIRST_ROW}<>"",$H{FIRST_ROW}<TODAY())']
    assert rule.dxf.numFmt.formatCode.endswith('"· passed"')


def test_empty_tracker_still_writes_a_valid_file(tmp_path):
    path = tmp_path / "empty.xlsx"
    write_xlsx([], path)
    sheet = load_workbook(path)["Tracker"]
    assert sheet.max_row == HEADER_ROW and not sheet.tables
    assert sheet["H11"].value == "–"  # no rejections yet
