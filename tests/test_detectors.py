import pytest

from aqa import load_config, scan_file
from aqa.detectors import fmt_time

CFG = load_config()


def by_type(issues, kind):
    return [i for i in issues if i.type == kind]


def test_clean_control_has_no_issues(clean_wav):
    issues, duration = scan_file(clean_wav, CFG)
    assert duration == pytest.approx(20.0, abs=0.01)
    assert issues == []


def test_four_second_gap_is_one_silence(gap_wav):
    issues, _ = scan_file(gap_wav, CFG)
    assert [i.type for i in issues] == ["Silence"]
    gap = issues[0]
    assert gap.start_s == pytest.approx(8.0, abs=0.1)
    assert gap.end_s == pytest.approx(12.0, abs=0.1)
    assert gap.value == pytest.approx(4.0, abs=0.1)
    assert gap.severity == "Low"  # 3-5 s band


def test_lead_in_and_lead_out_are_ignored(padded_wav):
    issues, _ = scan_file(padded_wav, CFG)
    assert by_type(issues, "Silence") == []


def test_clipped_burst_is_one_clipping_event(clipped_wav):
    issues, _ = scan_file(clipped_wav, CFG)
    clips = by_type(issues, "Clipping")
    assert len(clips) == 1
    assert clips[0].start_s == pytest.approx(10.0, abs=0.01)
    assert clips[0].end_s <= 10.21
    assert clips[0].value >= CFG["clipping"]["severity_samples"]["high"]
    assert clips[0].severity == "High"
    assert by_type(issues, "Silence") == []


def test_clipping_in_one_stereo_channel_is_found(stereo_one_channel_clipped_wav):
    issues, _ = scan_file(stereo_one_channel_clipped_wav, CFG)
    clips = by_type(issues, "Clipping")
    assert len(clips) == 1
    assert clips[0].start_s == pytest.approx(5.0, abs=0.01)


def test_plus_12_db_step_is_one_volume_jump(jump_wav):
    issues, _ = scan_file(jump_wav, CFG)
    assert [i.type for i in issues] == ["Volume jump"]
    jump = issues[0]
    assert jump.start_s == pytest.approx(10.0, abs=0.41)  # within one 400 ms window
    assert jump.value == pytest.approx(12.0, abs=1.5)
    assert jump.value > 0


def test_issue_row_has_timestamps_and_duration(gap_wav):
    row = scan_file(gap_wav, CFG)[0][0].as_row()
    assert row["start"].startswith("00:00:08.")
    assert row["duration_s"] == pytest.approx(4.0, abs=0.1)
    for key in ("file", "type", "start", "end", "duration_s", "severity", "value", "unit"):
        assert key in row


@pytest.mark.parametrize("seconds, text", [
    (0, "00:00:00.000"),
    (8.05, "00:00:08.050"),
    (3725.5, "01:02:05.500"),
])
def test_fmt_time(seconds, text):
    assert fmt_time(seconds) == text
