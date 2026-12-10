import copy

from openpyxl import load_workbook

from aqa import load_config
from aqa.detectors import Issue
from aqa.report import write_issue_log

ISSUES = [
    Issue("a.mp3", "Silence", 10.0, 14.0, "Low", 4.0, "s", "gap"),
    Issue("a.mp3", "Clipping", 20.0, 20.01, "Low", 3, "samples", "clip"),
    Issue("a.mp3", "Volume jump", 30.0, 30.8, "Medium", 13.5, "dB", "jump"),
]


def test_report_only_silence_goes_to_info_sheet(tmp_path):
    cfg = load_config()
    assert cfg["silence"]["report_only"] is True
    wb = load_workbook(write_issue_log(ISSUES, {"a.mp3": 60.0}, tmp_path / "log.xlsx", cfg=cfg))
    assert wb.sheetnames == ["Issues", "Info", "Summary", "Precision"]
    issues = [r[3] for r in wb["Issues"].iter_rows(min_row=2, values_only=True)]
    info = [r[3] for r in wb["Info"].iter_rows(min_row=2, values_only=True)]
    assert issues == ["Clipping", "Volume jump"]
    assert info == ["Silence"]
    assert wb["Info"]["A2"].value == "INFO-001"
    assert wb["Info"].max_column == 12  # no verdict column on the Info sheet
    precision_types = [wb["Precision"].cell(r, 1).value for r in range(5, 8)]
    assert precision_types == ["Clipping", "Volume jump", "Overall"]


def test_silence_counts_as_defect_when_report_only_is_off(tmp_path):
    cfg = copy.deepcopy(load_config())
    cfg["silence"]["report_only"] = False
    wb = load_workbook(write_issue_log(ISSUES, {"a.mp3": 60.0}, tmp_path / "log.xlsx", cfg=cfg))
    assert "Info" not in wb.sheetnames
    assert [r[3] for r in wb["Issues"].iter_rows(min_row=2, values_only=True)] == \
        ["Silence", "Clipping", "Volume jump"]
