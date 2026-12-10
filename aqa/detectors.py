"""The three detectors: long silence, clipping and sudden volume jumps.

All detectors take a mono float signal in [-1, 1] and its sample rate, and
return a list of Issue records. Thresholds come from config.yaml.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import librosa
import numpy as np

from aqa.config import load_config

EPS = 1e-10


@dataclass
class Issue:
    file: str
    type: str  # "Silence" | "Clipping" | "Volume jump"
    start_s: float
    end_s: float
    severity: str  # "Low" | "Medium" | "High"
    value: float
    unit: str
    detail: str

    @property
    def duration_s(self) -> float:
        return round(self.end_s - self.start_s, 3)

    def as_row(self) -> dict:
        row = asdict(self)
        row["duration_s"] = self.duration_s
        row["start"] = fmt_time(self.start_s)
        row["end"] = fmt_time(self.end_s)
        return row


def fmt_time(seconds: float) -> str:
    """Seconds -> hh:mm:ss.mmm"""
    ms_total = int(round(max(seconds, 0.0) * 1000))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _severity(value: float, levels: dict) -> str:
    if value >= levels["high"]:
        return "High"
    if value >= levels["medium"]:
        return "Medium"
    return "Low"


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) index pairs of consecutive True values."""
    if mask.size == 0:
        return []
    padded = np.concatenate([[False], mask, [False]])
    edges = np.flatnonzero(np.diff(padded.astype(np.int8)))
    return list(zip(edges[0::2], edges[1::2]))


def _merge_sum(spans: list[list[float]], gap: float) -> list[list[float]]:
    """Merge [start, end, count] spans closer than `gap` seconds, summing counts."""
    merged: list[list[float]] = []
    for start, end, count in sorted(spans):
        if merged and start - merged[-1][1] <= gap:
            merged[-1][1] = max(merged[-1][1], end)
            merged[-1][2] += count
        else:
            merged.append([start, end, count])
    return merged


def rms_db(y: np.ndarray, sr: int, frame_s: float) -> np.ndarray:
    """RMS level in dBFS per non-overlapping frame (full-scale sine = -3 dBFS)."""
    n = max(int(round(frame_s * sr)), 1)
    usable = (len(y) // n) * n
    if usable == 0:
        return np.array([])
    frames = y[:usable].reshape(-1, n)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    return 20 * np.log10(rms + EPS)


# --------------------------------------------------------------------------- silence

def detect_silence(y: np.ndarray, sr: int, cfg: dict, file: str = "") -> list[Issue]:
    c = cfg["silence"]
    frame_s = cfg["analysis"]["frame_s"]
    db = rms_db(y, sr, frame_s)
    quiet = db < c["threshold_dbfs"]
    voiced = np.flatnonzero(~quiet)
    if voiced.size == 0:
        return []  # nothing but silence: not a chapter, nothing to compare against
    first, last = voiced[0], voiced[-1]

    issues = []
    for a, b in _runs(quiet):
        if c["ignore_lead_in_out"] and (a < first or b > last):
            continue  # padding before the first word / after the last word
        dur = (b - a) * frame_s
        if dur < c["min_duration_s"]:
            continue
        level = float(np.mean(db[a:b]))
        issues.append(Issue(
            file=file, type="Silence",
            start_s=round(a * frame_s, 3), end_s=round(b * frame_s, 3),
            severity=_severity(dur, c["severity_s"]),
            value=round(dur, 2), unit="s",
            detail=f"{dur:.2f} s below {c['threshold_dbfs']:.0f} dBFS (mean {level:.1f} dBFS)",
        ))
    return issues


# --------------------------------------------------------------------------- clipping

def detect_clipping(y: np.ndarray, sr: int, cfg: dict, file: str = "") -> list[Issue]:
    c = cfg["clipping"]
    # Per-channel check: averaging stereo to mono would hide a clipped channel.
    peak = np.abs(np.atleast_2d(y)).max(axis=0)
    hot = peak >= c["amplitude"]
    spans = [[a / sr, b / sr, float(b - a)] for a, b in _runs(hot) if b - a >= c["min_run_samples"]]
    issues = []
    for start, end, n_clipped in _merge_sum(spans, c["merge_gap_s"]):
        n = int(n_clipped)
        issues.append(Issue(
            file=file, type="Clipping",
            start_s=round(start, 3), end_s=round(max(end, start + 0.001), 3),
            severity=_severity(n, c["severity_samples"]),
            value=n, unit="samples",
            detail=f"{n} samples at |x| >= {c['amplitude']} in runs of {c['min_run_samples']}+",
        ))
    return issues


# --------------------------------------------------------------------------- volume jump

def detect_volume_jumps(y: np.ndarray, sr: int, cfg: dict, file: str = "") -> list[Issue]:
    c = cfg["volume_jump"]
    win = c["window_s"]
    level = rms_db(y, sr, win)  # one RMS level per 400 ms window
    n = level.size
    k = max(int(round(c["context_s"] / win)), 1)
    voiced = level > c["voiced_floor_dbfs"]

    # Deviation of each voiced window from the reader's current level
    # (median of the voiced windows in the preceding context).
    dev = np.zeros(n)
    for i in range(k, n):
        ctx = level[i - k:i][voiced[i - k:i]]
        if voiced[i] and ctx.size >= k // 2:
            dev[i] = level[i] - np.median(ctx)

    spans: list[list[float]] = []
    for sign in (1, -1):
        for a, b in _runs(sign * dev > c["threshold_db"]):
            if b - a < c["min_hold_windows"]:
                continue  # one loud or soft syllable, not a level change
            peak = a + int(np.argmax(np.abs(dev[a:b])))
            spans.append([a * win, b * win, float(dev[peak])])

    # Merge events closer than merge_gap_s, keeping the biggest deviation.
    clusters: list[list[float]] = []
    for s in sorted(spans):
        if clusters and s[0] - clusters[-1][1] <= c["merge_gap_s"]:
            clusters[-1][1] = max(clusters[-1][1], s[1])
            if abs(s[2]) > abs(clusters[-1][2]):
                clusters[-1][2] = s[2]
        else:
            clusters.append(list(s))

    issues = []
    for start, end, step in clusters:
        issues.append(Issue(
            file=file, type="Volume jump",
            start_s=round(start, 3), end_s=round(end, 3),
            severity=_severity(abs(step), c["severity_db"]),
            value=round(step, 1), unit="dB",
            detail=(f"{step:+.1f} dB vs the previous {c['context_s']:g} s of speech, "
                    f"held for {end - start:.1f} s ({int(win * 1000)} ms windows)"),
        ))
    return issues


# --------------------------------------------------------------------------- entry points

def load_audio(path: str | Path) -> tuple[np.ndarray, int]:
    """Float32 at the file's native rate and channel layout: (samples,) or (channels, samples).

    No resampling and no downmix, so true sample peaks are kept for the clipping check.
    """
    y, sr = librosa.load(str(path), sr=None, mono=False)
    return y, int(sr)


def to_mono(y: np.ndarray) -> np.ndarray:
    return y if y.ndim == 1 else y.mean(axis=0)


def scan_audio(y: np.ndarray, sr: int, cfg: dict | None = None, file: str = "") -> list[Issue]:
    """y is (samples,) or (channels, samples). Level detectors use the mono mix;
    clipping is checked on every channel."""
    cfg = cfg or load_config()
    mono = to_mono(y)
    issues = (
        detect_silence(mono, sr, cfg, file)
        + detect_clipping(y, sr, cfg, file)
        + detect_volume_jumps(mono, sr, cfg, file)
    )
    return sorted(issues, key=lambda i: (i.file, i.start_s, i.type))


def scan_file(path: str | Path, cfg: dict | None = None) -> tuple[list[Issue], float]:
    y, sr = load_audio(path)
    return scan_audio(y, sr, cfg, Path(path).name), y.shape[-1] / sr
