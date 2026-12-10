"""Excel issue log styled like a QA tracker: Issues, Summary and Precision sheets."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from aqa.config import load_config, load_reasons
from aqa.detectors import Issue

TYPES = ["Silence", "Clipping", "Volume jump"]
VERDICT_HEADER = "Maria's verdict (Real/False)"

HEADER_FILL = PatternFill("solid", fgColor="1F2937")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SUBTLE_FILL = PatternFill("solid", fgColor="F3F4F6")
REVIEW_FILL = PatternFill("solid", fgColor="FFF7E0")
THIN = Side(style="thin", color="D1D5DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
SEVERITY_FILL = {
    "High": PatternFill("solid", fgColor="FDE2E1"),
    "Medium": PatternFill("solid", fgColor="FEF3C7"),
    "Low": PatternFill("solid", fgColor="E0F2FE"),
}

ISSUE_COLUMNS = [
    # header, width, key in Issue.as_row() (None = filled separately)
    ("ID", 8, None),
    ("File", 44, "file"),
    ("Title", 30, None),
    ("Type", 13, "type"),
    ("Start", 14, "start"),
    ("End", 14, "end"),
    ("Start (s)", 10, "start_s"),
    ("Duration (s)", 12, "duration_s"),
    ("Severity", 10, "severity"),
    ("Measured value", 15, "value"),
    ("Unit", 9, "unit"),
    ("Detail", 58, "detail"),
    (VERDICT_HEADER, 16, None),
]


def _header(ws, row: int, headers: list[str]) -> None:
    for col, text in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=text)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER


def report_only_types(cfg: dict | None = None) -> set[str]:
    """Types listed for awareness on the Info sheet but not counted as defects."""
    cfg = cfg or load_config()
    return {"Silence"} if cfg["silence"].get("report_only") else set()


def _issues_sheet(ws, issues: list[Issue], titles: dict[str, str],
                  title: str = "Issues", prefix: str = "AQA", verdict: bool = True) -> None:
    columns = ISSUE_COLUMNS if verdict else ISSUE_COLUMNS[:-1]
    ws.title = title
    _header(ws, 1, [c[0] for c in columns])
    ws.row_dimensions[1].height = 32
    for r, issue in enumerate(issues, start=2):
        row = issue.as_row()
        values = []
        for header, _, key in columns:
            if header == "ID":
                values.append(f"{prefix}-{r - 1:03d}")
            elif header == "Title":
                values.append(titles.get(issue.file, ""))
            elif key is None:
                values.append(None)
            else:
                values.append(row[key])
        for c, value in enumerate(values, start=1):
            cell = ws.cell(row=r, column=c, value=value)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=header_wraps(c))
        ws.cell(row=r, column=9).fill = SEVERITY_FILL[issue.severity]
        if verdict:
            ws.cell(row=r, column=13).fill = REVIEW_FILL

    for c, (_, width, _) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(c)].width = width
    last = max(len(issues) + 1, 2)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{last}"
    for col in "GHJ":
        for r in range(2, last + 1):
            ws[f"{col}{r}"].number_format = "0.00" if col != "J" else "0.0"
    if not verdict:
        return

    dv = DataValidation(type="list", formula1='"Real,False"', allow_blank=True,
                        showErrorMessage=True, errorTitle="Real or False",
                        error="Type Real if you heard a genuine defect, False if not.")
    dv.add(f"M2:M{max(last, 2)}")
    ws.add_data_validation(dv)
    rng = f"M2:M{last}"
    ws.conditional_formatting.add(rng, FormulaRule(formula=['UPPER($M2&"")="REAL"'],
                                  fill=PatternFill("solid", fgColor="DCFCE7"), font=Font(color="166534", bold=True)))
    ws.conditional_formatting.add(rng, FormulaRule(formula=['UPPER($M2&"")="FALSE"'],
                                  fill=PatternFill("solid", fgColor="FEE2E2"), font=Font(color="991B1B", bold=True)))


def header_wraps(col: int) -> bool:
    return ISSUE_COLUMNS[col - 1][0] in {"Detail", "Title"}


def _summary_sheet(ws, files: list[str], titles: dict[str, str], durations: dict[str, float],
                   counts: dict[str, int], info_types: set[str]) -> None:
    ws["A1"] = "Audiobook audio QA: summary"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Scan date {date.today().isoformat()} | {len(files)} files | " \
               f"{sum(durations.values()) / 60:.1f} min of audio | counts update from the Issues sheet"
    ws["A2"].font = Font(color="6B7280")

    headers = ["File", "Title", "Duration (min)",
               *[f"{t} (info)" if t in info_types else t for t in TYPES], "Defect flags", "Defects per hour"]
    _header(ws, 4, headers)
    for i, f in enumerate(files, start=5):
        ws.cell(row=i, column=1, value=f)
        ws.cell(row=i, column=2, value=titles.get(f, ""))
        ws.cell(row=i, column=3, value=round(durations.get(f, 0) / 60, 2)).number_format = "0.0"
        for j, t in enumerate(TYPES, start=4):
            sheet = "Info" if t in info_types else "Issues"
            last = max(counts[sheet] + 1, 2)
            ws.cell(row=i, column=j,
                    value=f'=COUNTIFS({sheet}!$B$2:$B${last},$A{i},{sheet}!$D$2:$D${last},"{t}")')
        defect_cells = [f"{get_column_letter(j)}{i}" for j, t in enumerate(TYPES, start=4) if t not in info_types]
        ws.cell(row=i, column=7, value=f"=SUM({','.join(defect_cells)})")
        ws.cell(row=i, column=8, value=f'=IF(C{i}=0,"",G{i}/(C{i}/60))').number_format = "0.0"
    tot = 5 + len(files)
    ws.cell(row=tot, column=1, value="Total")
    for col in range(3, 8):
        L = get_column_letter(col)
        ws.cell(row=tot, column=col, value=f"=SUM({L}5:{L}{tot - 1})")
    ws.cell(row=tot, column=3).number_format = "0.0"
    ws.cell(row=tot, column=8, value=f'=IF(C{tot}=0,"",G{tot}/(C{tot}/60))').number_format = "0.0"
    for col in range(1, 9):
        c = ws.cell(row=tot, column=col)
        c.font = Font(bold=True)
        c.fill = SUBTLE_FILL
    for r in range(5, tot + 1):
        for col in range(1, 9):
            ws.cell(row=r, column=col).border = BORDER

    # Thresholds used for this scan, with the reason for each.
    cfg, reasons = load_config(), load_reasons()
    start = tot + 3
    ws.cell(row=start - 1, column=1, value="Thresholds used (from config.yaml)").font = Font(bold=True, size=12)
    _header(ws, start, ["Setting", "Value", "Reason"])
    r = start + 1
    for section, values in cfg.items():
        for key, value in values.items():
            ws.cell(row=r, column=1, value=f"{section}.{key}")
            ws.cell(row=r, column=2, value=str(value))
            ws.cell(row=r, column=3, value=reasons.get(f"{section}.{key}", ""))
            ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=8)
            ws.cell(row=r, column=3).alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[r].height = 48
            r += 1

    widths = [44, 30, 14, 11, 11, 13, 12, 14]
    for col, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:H{tot - 1}"


def _precision_sheet(ws, n: int, types: list[str], info_types: set[str]) -> None:
    ws["A1"] = "Precision from listening review"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = ("Precision = Real / (Real + False). Only rows with a verdict count. "
                "Coverage shows how many flags have been reviewed so far.")
    ws["A2"].font = Font(color="6B7280")
    if info_types:
        ws["A3"] = (f"{', '.join(sorted(info_types))} is report-only (Info sheet) and is not counted "
                    "as a defect here.")
        ws["A3"].font = Font(color="6B7280", italic=True)
    _header(ws, 4, ["Type", "Flags", "Reviewed", "Real", "False", "Precision", "Review coverage"])
    last = max(n + 1, 2)
    T, V = f"Issues!$D$2:$D${last}", f"Issues!$M$2:$M${last}"
    for i, t in enumerate([*types, "Overall"], start=5):
        ws.cell(row=i, column=1, value=t)
        if t == "Overall":
            ws.cell(row=i, column=2, value=f"=SUM(B5:B{i - 1})")
            ws.cell(row=i, column=4, value=f"=SUM(D5:D{i - 1})")
            ws.cell(row=i, column=5, value=f"=SUM(E5:E{i - 1})")
        else:
            ws.cell(row=i, column=2, value=f'=COUNTIF({T},"{t}")')
            # V&"" turns a logical FALSE (Excel's auto-conversion of typed "False") into text.
            ws.cell(row=i, column=4, value=f'=SUMPRODUCT(({T}="{t}")*(UPPER({V}&"")="REAL"))')
            ws.cell(row=i, column=5, value=f'=SUMPRODUCT(({T}="{t}")*(UPPER({V}&"")="FALSE"))')
        ws.cell(row=i, column=3, value=f"=D{i}+E{i}")
        ws.cell(row=i, column=6, value=f'=IF(C{i}=0,"not reviewed",D{i}/C{i})').number_format = "0.0%"
        ws.cell(row=i, column=7, value=f'=IF(B{i}=0,"",C{i}/B{i})').number_format = "0%"
        for col in range(1, 8):
            ws.cell(row=i, column=col).border = BORDER
            if t == "Overall":
                ws.cell(row=i, column=col).font = Font(bold=True)
                ws.cell(row=i, column=col).fill = SUBTLE_FILL
    for col, w in enumerate([16, 9, 11, 9, 9, 14, 16], start=1):
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A5"


def build_workbook(issues: list[Issue], durations: dict[str, float],
                   titles: dict[str, str] | None = None, cfg: dict | None = None) -> Workbook:
    """Defects go to Issues (with the verdict column); report-only types go to Info."""
    titles = titles or {}
    info_types = report_only_types(cfg)
    defects = [i for i in issues if i.type not in info_types]
    info = [i for i in issues if i.type in info_types]
    wb = Workbook()
    _issues_sheet(wb.active, defects, titles)
    if info_types:
        _issues_sheet(wb.create_sheet("Info"), info, titles, title="Info", prefix="INFO", verdict=False)
    files = sorted(durations)
    _summary_sheet(wb.create_sheet("Summary"), files, titles, durations,
                   {"Issues": len(defects), "Info": len(info)}, info_types)
    _precision_sheet(wb.create_sheet("Precision"), len(defects),
                     [t for t in TYPES if t not in info_types], info_types)
    return wb


def write_issue_log(issues, durations, out: str | Path, titles=None, cfg=None) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_workbook(issues, durations, titles, cfg).save(out)
    return out


def issue_log_bytes(issues, durations, titles=None, cfg=None) -> bytes:
    buf = BytesIO()
    build_workbook(issues, durations, titles, cfg).save(buf)
    return buf.getvalue()


def read_verdicts(path: str | Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="Issues")
    df[VERDICT_HEADER] = df[VERDICT_HEADER].astype("string").str.strip().str.capitalize()
    return df


def precision_table(df: pd.DataFrame) -> pd.DataFrame:
    """Precision per type from the verdict column (computed in Python, matches the sheet)."""
    rows = []
    for t in [*[t for t in TYPES if t in set(df["Type"])], "Overall"]:
        part = df if t == "Overall" else df[df["Type"] == t]
        verdict = part[VERDICT_HEADER]
        real, false = int((verdict == "Real").sum()), int((verdict == "False").sum())
        reviewed = real + false
        rows.append({
            "Type": t, "Flags": len(part), "Reviewed": reviewed, "Real": real, "False": false,
            "Precision": real / reviewed if reviewed else None,
            "Coverage": reviewed / len(part) if len(part) else None,
        })
    return pd.DataFrame(rows)
