"""Spreadsheet export: the tracker as one formatted .xlsx sheet, dashboard on top.

    row 1      title banner
    row 2      "built from your inbox" + today's date
    rows 4-11  dashboard: Pipeline chart | Applications-per-week chart | four number cards
    row 13     table header
    row 14+    one row per application: active ones first, rejected ones struck through

What depends on today's date is an Excel formula, so the file stays right after the
day it was made: "Days since last contact" (=TODAY()-...), the pipeline counts behind
the first chart, three of the cards, and two conditional formats (open applications
quiet for QUIET_DAYS are greyed; passed deadlines are greyed and labelled "passed").
History doesn't change, so the per-week chart and "median days to a rejection" are
computed once, on export.

Colours: status colours carry meaning and are the same in every theme; the theme only
changes the frame (banner, headers, background). Pick one with `export --theme`.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from statistics import median

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title
from openpyxl.drawing.text import (
    CharacterProperties,
    Paragraph,
    ParagraphProperties,
    RegularTextRun,
)
from openpyxl.formatting.rule import FormulaRule, Rule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from job_application_tracker.models import Application, Status

QUIET_DAYS = 30  # no news for this long: probably no answer is coming

COLUMNS = [  # (header, column width). The order here is the order in the table.
    ("Company", 24),
    ("Role", 40),
    ("Status", 14),
    ("Applied on", 13),
    ("Last contact", 13),
    ("Days since last contact", 12),
    ("Next step", 38),
    ("Deadline", 19),  # room for "23 Nov 2026 · passed"
    ("Job ref", 13),
    ("Emails", 9),
]
COL = {name: get_column_letter(i) for i, (name, _) in enumerate(COLUMNS, start=1)}
LAST_COL = get_column_letter(len(COLUMNS))

DASH_TOP, DASH_BOTTOM = 4, 11  # dashboard rows
HEADER_ROW, FIRST_ROW = 13, 14  # table


@dataclass(frozen=True)
class Theme:
    banner: str  # title bar
    banner_text: str
    header: str  # table header and card labels
    header_text: str
    background: str  # around the dashboard
    accent: str  # big numbers on the cards
    line: str  # cell borders


THEMES = {
    "blush": Theme("D8A7AE", "3B2B2E", "EBCBCF", "3B2B2E", "F7ECED", "8E4A55", "E6D3D5"),
    "navy": Theme("1F2A44", "FFFFFF", "33415C", "FFFFFF", "F3F1EC", "1F2A44", "D9D6CF"),
    "lavender": Theme("5B4B8A", "FFFFFF", "7E6BB0", "FFFFFF", "F2EFF8", "4B3C78", "DAD3EA"),
}
DEFAULT_THEME = "lavender"


@dataclass(frozen=True)
class StatusStyle:
    fill: str  # pastel cell background
    text: str  # strong text colour on that background
    bar: str  # chart colour: between the two


STATUS_STYLE = {
    Status.APPLIED: StatusStyle("FCE4D6", "C55A11", "F4B183"),  # orange
    Status.ASSESSMENT: StatusStyle("E4DFEC", "7030A0", "B4A7D6"),  # purple
    Status.INTERVIEW: StatusStyle("DDEBF7", "2F5597", "9DC3E6"),  # blue
    Status.OFFER: StatusStyle("E2EFDA", "548235", "A9D08E"),  # green
    Status.REJECTED: StatusStyle("F8D7DA", "C00000", "E6A5AB"),  # red
}
OPEN = [Status.APPLIED, Status.ASSESSMENT, Status.INTERVIEW]  # waiting on someone
FONT, INK, MUTED, QUIET_FILL = "Calibri", "262626", "A6A6A6", "EDEDED"
DATE_FORMAT = "d mmm yyyy"


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


def _font(**style) -> Font:
    return Font(name=FONT, **{"color": INK, **style})


# --- Numbers for the dashboard (pure functions) -------------------------------------


def sort_for_sheet(applications: list[Application]) -> list[Application]:
    """Rejections at the bottom; newest contact first otherwise."""
    by_newest = sorted(applications, key=lambda a: (a.last_update, a.id or 0), reverse=True)
    return sorted(by_newest, key=lambda a: a.status is Status.REJECTED)  # stable sort


def started_on(app: Application) -> date | None:
    """When the application was sent: the confirmation date, else its first email."""
    return app.applied_on or app.first_contact


def week_start(day: date) -> date:
    """The Monday of that day's week."""
    return day - timedelta(days=day.weekday())


def weekly_counts(applications: list[Application], today: date) -> list[tuple[date, Counter]]:
    """(Monday of the week, how many applications sent that week per current status),
    for every week from the first application to today's week, empty weeks included."""
    starts = [(started_on(a), a.status) for a in applications if started_on(a)]
    if not starts:
        return []
    counts: dict[date, Counter] = {}
    week = week_start(min(d for d, _ in starts))
    while week <= week_start(today):
        counts[week] = Counter()
        week += timedelta(days=7)
    for day, status in starts:
        counts.setdefault(week_start(day), Counter())[status] += 1
    return sorted(counts.items())


def median_days_to_rejection(applications: list[Application]) -> float | None:
    """Typical wait between applying and a 'no' (rejected applications with a known date)."""
    waits = [
        (a.last_update - a.applied_on).days
        for a in applications
        if a.status is Status.REJECTED and a.applied_on
    ]
    return median(waits) if waits else None


# --- Writing the file ----------------------------------------------------------------


def write_xlsx(
    applications: list[Application],
    path: Path,
    generated_on: date | None = None,
    theme: str = DEFAULT_THEME,
) -> None:
    today = generated_on or date.today()
    colours = THEMES[theme]
    rows = sort_for_sheet(applications)
    end = max(FIRST_ROW + len(rows) - 1, FIRST_ROW)  # with no rows, formulas see one empty row

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tracker"
    sheet.sheet_view.showGridLines = False
    for i, (_, width) in enumerate(COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(i)].width = width
    for row in sheet.iter_rows(min_row=1, max_row=HEADER_ROW - 1, max_col=len(COLUMNS)):
        for cell in row:
            cell.fill = _fill(colours.background)
    for r in range(DASH_TOP, DASH_BOTTOM + 1):
        sheet.row_dimensions[r].height = 26

    data = workbook.create_sheet("Chart data")  # numbers behind the charts, hidden
    data.sheet_state = "hidden"

    _title(sheet, today, colours)
    _table(sheet, rows, colours)
    _pipeline_chart(sheet, data, end)
    _weekly_chart(sheet, data, weekly_counts(rows, today))
    _cards(sheet, rows, end, colours)

    sheet.page_setup.orientation = "landscape"  # printing: all columns on one page width
    sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = f"{HEADER_ROW}:{HEADER_ROW}"  # table header on every page

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def _merge(sheet, cells: str, value=None, fill=None, font=None, align="left", border=None):
    """Merge a range and style every cell in it (Excel draws borders per cell)."""
    if ":" not in cells:
        cells = f"{cells}:{cells}"  # a single cell: style it, nothing to merge
    else:
        sheet.merge_cells(cells)
    first = sheet[cells.split(":")[0]]
    first.value = value
    for row in sheet[cells]:
        for cell in row:
            if fill:
                cell.fill = _fill(fill)
            if border:
                cell.border = border
    first.font = font or _font()
    first.alignment = Alignment(
        horizontal=align, vertical="center", indent=1 if align == "left" else 0
    )
    return first


def _title(sheet, today: date, colours: Theme) -> None:
    sheet.row_dimensions[1].height = 46
    _merge(sheet, f"A1:{LAST_COL}1", "JOB APPLICATION TRACKER", colours.banner,
           _font(bold=True, size=20, color=colours.banner_text), align="center")  # fmt: skip
    sheet.row_dimensions[2].height = 24
    _merge(sheet, "A2:F2", f"Built automatically from your inbox · last updated {today:%d %b %Y}",
           font=_font(italic=True, color="7F7F7F"))  # fmt: skip
    date_cell = _merge(sheet, f"G2:{LAST_COL}2", "=TODAY()", font=_font(bold=True), align="right")
    date_cell.number_format = "dddd, d mmmm yyyy"


def _text_style(size_pt: int, bold: bool = False) -> RichText:
    props = CharacterProperties(sz=size_pt * 100, b=bold, solidFill="595959")
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=props), endParaRPr=props)])


def _style_chart(chart, title: str, width_cm: float, height_cm: float) -> None:
    """Small bold title, small grey axis text, no frame, no gridlines."""
    props = CharacterProperties(sz=1100, b=True, solidFill="404040")
    paragraph = Paragraph(
        pPr=ParagraphProperties(defRPr=props), r=[RegularTextRun(rPr=props, t=title)]
    )
    chart.title = Title(tx=Text(rich=RichText(p=[paragraph])), overlay=False)
    chart.x_axis.txPr = _text_style(9)
    chart.y_axis.txPr = _text_style(9)
    chart.width, chart.height = width_cm, height_cm
    chart.graphical_properties = GraphicalProperties(ln=None)  # no frame line
    chart.y_axis.majorGridlines = None


def _pipeline_chart(sheet, data, end: int) -> None:
    """One solid bar per status. The counts are COUNTIF formulas on the table: live."""
    statuses = f"Tracker!${COL['Status']}${FIRST_ROW}:${COL['Status']}${end}"
    data["A1"], data["B1"] = "Status", "Applications"
    for r, status in enumerate(Status, start=2):
        data.cell(row=r, column=1, value=status.value.capitalize())
        data.cell(row=r, column=2, value=f'=COUNTIF({statuses},"{status.value.capitalize()}")')

    chart = BarChart()
    chart.type, chart.legend = "bar", None
    chart.add_data(
        Reference(data, min_col=2, min_row=1, max_row=len(Status) + 1), titles_from_data=True
    )
    chart.set_categories(Reference(data, min_col=1, min_row=2, max_row=len(Status) + 1))
    series = chart.series[0]
    for i, status in enumerate(Status):
        point = DataPoint(idx=i)
        point.graphicalProperties.solidFill = STATUS_STYLE[status].bar
        point.graphicalProperties.line.noFill = True
        series.dPt.append(point)
    series.dLbls = DataLabelList()  # just the number at the end of each bar
    series.dLbls.showVal = True
    series.dLbls.showCatName = series.dLbls.showSerName = series.dLbls.showLegendKey = False
    series.dLbls.txPr = _text_style(10, bold=True)
    chart.gapWidth = 40
    chart.x_axis.scaling.orientation = "maxMin"  # first status on top
    chart.x_axis.delete, chart.y_axis.delete = False, True  # labels yes, number axis no
    _style_chart(chart, "Pipeline", 12.0, 7.2)
    sheet.add_chart(chart, f"A{DASH_TOP}")


def _weekly_chart(sheet, data, weeks: list[tuple[date, Counter]]) -> None:
    """Applications sent per week, stacked by the status they have now."""
    if not weeks:
        return
    shown = [s for s in Status if any(counts[s] for _, counts in weeks)]  # skip empty series
    data["D1"] = "Week"
    for c, status in enumerate(shown, start=5):
        data.cell(row=1, column=c, value=status.value.capitalize())
    for r, (monday, counts) in enumerate(weeks, start=2):
        data.cell(row=r, column=4, value=f"{monday.day} {monday:%b}")
        for c, status in enumerate(shown, start=5):
            data.cell(row=r, column=c, value=counts[status])

    chart = BarChart()
    chart.type, chart.grouping, chart.overlap = "col", "stacked", 100
    last = len(weeks) + 1
    chart.add_data(Reference(data, min_col=5, max_col=4 + len(shown), min_row=1, max_row=last),
                   titles_from_data=True)  # fmt: skip
    chart.set_categories(Reference(data, min_col=4, min_row=2, max_row=last))
    for series, status in zip(chart.series, shown):
        series.graphicalProperties.solidFill = STATUS_STYLE[status].bar
        series.graphicalProperties.line.noFill = True
    chart.gapWidth = 50
    busiest = max(sum(counts.values()) for _, counts in weeks)
    if busiest <= 12:
        chart.y_axis.majorUnit = 1  # whole applications, not "2.5"
    chart.legend.position = "b"
    chart.x_axis.delete, chart.y_axis.delete = False, False
    chart.legend.txPr = _text_style(9)
    _style_chart(chart, "Applications sent per week, by status today", 14.5, 7.2)
    sheet.add_chart(chart, f"D{DASH_TOP}")


def _cards(sheet, applications: list[Application], end: int, colours: Theme) -> None:
    """Four stacked cards on the right: a label on top of a big number."""
    statuses = f"${COL['Status']}${FIRST_ROW}:${COL['Status']}${end}"
    days = f"${COL['Days since last contact']}${FIRST_ROW}:${COL['Days since last contact']}${end}"
    total = f"H{DASH_TOP + 1}"
    quiet = "+".join(
        f'COUNTIFS({statuses},"{s.value.capitalize()}",{days},">={QUIET_DAYS}")' for s in OPEN
    )
    wait = median_days_to_rejection(applications)
    cards = [
        ("Total applications", f"=COUNTA(${COL['Company']}${FIRST_ROW}:${COL['Company']}${end})", "0"),
        ("Response rate", f'=IF({total}=0,0,1-COUNTIF({statuses},"Applied")/{total})', "0%"),
        (f"Quiet for {QUIET_DAYS}+ days", f"={quiet}", "0"),
        ("Median days to a rejection", round(wait) if wait is not None else "–", "0"),
    ]  # fmt: skip
    line = Side(style="thin", color=colours.line)
    box = Border(left=line, right=line, top=line, bottom=line)
    for k, (label, value, number_format) in enumerate(cards):
        r = DASH_TOP + 2 * k
        _merge(sheet, f"H{r}:{LAST_COL}{r}", label, colours.header,
               _font(bold=True, color=colours.header_text), align="center", border=box)  # fmt: skip
        cell = _merge(sheet, f"H{r + 1}:{LAST_COL}{r + 1}", value, "FFFFFF",
                      _font(bold=True, size=16, color=colours.accent), align="center", border=box)  # fmt: skip
        cell.number_format = number_format


def _table(sheet, applications: list[Application], colours: Theme) -> None:
    line = Side(style="thin", color=colours.line)
    box = Border(left=line, right=line, top=line, bottom=line)
    sheet.row_dimensions[HEADER_ROW].height = 32
    for i, (name, _) in enumerate(COLUMNS, start=1):
        cell = sheet.cell(row=HEADER_ROW, column=i, value=name)
        cell.fill, cell.border = _fill(colours.header), box
        cell.font = _font(bold=True, color=colours.header_text)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for r, app in enumerate(applications, start=FIRST_ROW):
        values = {
            "Company": app.company,
            "Role": app.role,
            "Status": app.status.value.capitalize(),
            "Applied on": app.applied_on,
            "Last contact": app.last_update,
            "Days since last contact": f"=TODAY()-{COL['Last contact']}{r}",
            "Next step": app.next_step,
            "Deadline": app.deadline,
            "Job ref": app.job_ref,
            "Emails": len(app.email_ids),
        }
        rejected = app.status is Status.REJECTED
        for c, (name, _) in enumerate(COLUMNS, start=1):
            cell = sheet.cell(row=r, column=c, value=values[name])
            cell.border = box
            cell.font = _font(color=MUTED, strike=True) if rejected else _font()
            if name in ("Applied on", "Last contact", "Deadline"):
                cell.number_format = DATE_FORMAT
            if name in ("Days since last contact", "Emails"):
                cell.alignment = Alignment(horizontal="center")
                cell.number_format = "0"
        style = STATUS_STYLE[app.status]
        status = sheet[f"{COL['Status']}{r}"]
        status.fill = _fill(style.fill)
        status.font = _font(color=MUTED, strike=True) if rejected else _font(color=style.text)
        status.alignment = Alignment(horizontal="center")

    if not applications:  # a new user's first run: header only, nothing to format
        return
    end = FIRST_ROW + len(applications) - 1
    table = Table(displayName="Applications", ref=f"A{HEADER_ROW}:{LAST_COL}{end}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    sheet.add_table(table)  # filter buttons, and Excel shows the headers while scrolling

    # Live: still open but no news for QUIET_DAYS -> greyed (a fact, not a to-do).
    days, status_col, first = COL["Days since last contact"], COL["Status"], FIRST_ROW
    is_open = ",".join(f'${status_col}{first}="{s.value.capitalize()}"' for s in OPEN)
    sheet.conditional_formatting.add(
        f"{days}{first}:{days}{end}",
        FormulaRule(formula=[f"AND(OR({is_open}),${days}{first}>={QUIET_DAYS})"],
                    fill=_fill(QUIET_FILL), font=Font(color="7F7F7F")),
    )  # fmt: skip

    # Live: the deadline is in the past -> nothing to act on any more (done, or missed).
    deadline, step = COL["Deadline"], COL["Next step"]
    passed = DifferentialStyle(
        font=Font(color=MUTED, italic=True),
        numFmt=NumberFormat(numFmtId=200, formatCode=f'{DATE_FORMAT} "· passed"'),
    )
    sheet.conditional_formatting.add(
        f"{step}{first}:{deadline}{end}",
        Rule(type="expression", dxf=passed,
             formula=[f'AND(${deadline}{first}<>"",${deadline}{first}<TODAY())']),
    )  # fmt: skip
