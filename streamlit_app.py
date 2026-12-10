"""Audiobook Audio QA: Streamlit front end.

Pick a sample excerpt or upload a chapter, see flagged regions on the waveform,
listen to each flag, and download the Excel issue log.
"""

from __future__ import annotations

import copy
import hashlib
import io
import re
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import soundfile as sf  # noqa: E402
import streamlit as st  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from aqa.config import load_config, load_reasons  # noqa: E402
from aqa.detectors import load_audio, scan_audio, to_mono  # noqa: E402
from aqa.report import issue_log_bytes, report_only_types  # noqa: E402

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT / "samples"
COLORS = {"Silence": "#64748B", "Clipping": "#DC2626", "Volume jump": "#D97706"}
PAGE_SIZE = 8

st.set_page_config(page_title="Audiobook Audio QA", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; max-width: 1200px;}
      div[data-testid="stMetricValue"] {font-size: 1.6rem;}
      .flag-head {font-weight: 600; margin-bottom: 0.1rem;}
      .flag-meta {color: #6B7280; font-size: 0.85rem; margin-bottom: 0.9rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------- data

@st.cache_data(show_spinner=False)
def sample_catalog() -> dict[str, dict]:
    """Sample file -> metadata parsed from samples/ATTRIBUTION.md."""
    catalog = {}
    text = (SAMPLES / "ATTRIBUTION.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        m = re.match(r"\| `(.+?)` \| (.+?) \| (.+?) \| (.+?) \| (.+?) \| \[(.+?)\]\((.+?)\) \|", line)
        if m:
            f, story, author, reader, excerpt, coll, url = m.groups()
            catalog[f] = dict(story=story, author=author, reader=reader, excerpt=excerpt,
                              collection=coll, url=url)
    return catalog


@st.cache_data(show_spinner=False, max_entries=4)
def decode(data: bytes, suffix: str) -> tuple[np.ndarray, int]:
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        return load_audio(path)
    finally:
        Path(path).unlink(missing_ok=True)


@st.cache_data(show_spinner=False, max_entries=16)
def run_scan(key: str, _y: np.ndarray, sr: int, cfg: dict, name: str):
    return scan_audio(_y, sr, cfg, name)


def clip_wav(y: np.ndarray, sr: int, start: float, end: float, pad: float = 2.0) -> bytes:
    a = max(int((start - pad) * sr), 0)
    b = min(int((end + pad) * sr), y.shape[-1])
    buf = io.BytesIO()
    sf.write(buf, y[..., a:b].T, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def waveform(y: np.ndarray, sr: int, issues) -> plt.Figure:
    mono = to_mono(y)
    duration = mono.size / sr
    bins = min(2400, mono.size)
    usable = (mono.size // bins) * bins
    frames = mono[:usable].reshape(bins, -1)
    t = np.linspace(0, usable / sr, bins)

    fig, ax = plt.subplots(figsize=(12, 2.8), dpi=150)
    ax.fill_between(t, frames.min(axis=1), frames.max(axis=1), color="#334155", linewidth=0)
    min_width = duration * 0.004  # keep millisecond-long clipping events visible
    for i in issues:
        color = COLORS[i.type]
        width = max(i.end_s - i.start_s, min_width)
        ax.axvspan(i.start_s, i.start_s + width, color=color, alpha=0.28, linewidth=0)
        ax.axvline(i.start_s, color=color, linewidth=1.0, alpha=0.9)
    ax.set_xlim(0, duration)
    ax.set_ylim(-1.05, 1.05)
    ax.set_yticks([-1, 0, 1])
    ax.set_xlabel("Time")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda s, _: f"{int(s // 60)}:{int(s % 60):02d}"))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors="#4B5563", labelsize=8)
    ax.grid(axis="x", color="#E5E7EB", linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(handles=[Patch(color=c, alpha=0.5, label=k) for k, c in COLORS.items()],
              loc="upper right", ncol=3, frameon=False, fontsize=8)
    fig.tight_layout()
    return fig


# --------------------------------------------------------------------------- sidebar

base_cfg = load_config()
reasons = load_reasons()

with st.sidebar:
    st.header("Audio")
    source = st.radio("Source", ["Sample excerpt", "Upload a file"], label_visibility="collapsed")
    catalog = sample_catalog()
    if source == "Sample excerpt":
        labels = {f"{m['story']} (read by {m['reader']})": f for f, m in catalog.items()}
        choice = labels[st.selectbox("Sample excerpt", list(labels))]
        name, data, suffix = choice, (SAMPLES / choice).read_bytes(), ".flac"
        meta = catalog[choice]
        st.caption(f"{meta['story']} by {meta['author']}, read by {meta['reader']}. "
                   f"Excerpt {meta['excerpt']}. Public domain, from "
                   f"[LibriVox]({meta['url']}).")
    else:
        up = st.file_uploader("MP3, WAV, FLAC or OGG", type=["mp3", "wav", "flac", "ogg"])
        if up is None:
            st.info("Upload a chapter to scan it, or switch to a sample excerpt.")
            st.stop()
        name, data, suffix = up.name, up.getvalue(), Path(up.name).suffix.lower()

    st.header("Thresholds")
    st.caption("Defaults come from config.yaml. Changes here only affect this session.")
    cfg = copy.deepcopy(base_cfg)
    cfg["silence"]["threshold_dbfs"] = st.slider(
        "Silence gate (dBFS)", -70.0, -30.0, float(base_cfg["silence"]["threshold_dbfs"]), 1.0,
        help=reasons.get("silence.threshold_dbfs"))
    cfg["silence"]["min_duration_s"] = st.slider(
        "Minimum silence (s)", 1.0, 10.0, float(base_cfg["silence"]["min_duration_s"]), 0.5,
        help=reasons.get("silence.min_duration_s"))
    cfg["clipping"]["min_run_samples"] = st.slider(
        "Clipping run (samples)", 1, 20, int(base_cfg["clipping"]["min_run_samples"]), 1,
        help=reasons.get("clipping.min_run_samples"))
    cfg["volume_jump"]["threshold_db"] = st.slider(
        "Volume jump (dB)", 6.0, 20.0, float(base_cfg["volume_jump"]["threshold_db"]), 0.5,
        help=reasons.get("volume_jump.threshold_db"))


# --------------------------------------------------------------------------- main

st.title("Audiobook Audio QA")
st.caption("Flags long silences, clipping and sudden volume jumps in narrated audio, "
           "with a timestamped issue log for a human listener to confirm.")

with st.spinner("Decoding and scanning..."):
    try:
        y, sr = decode(data, suffix)
    except Exception as exc:  # unreadable or unsupported file
        st.error(f"Could not read this file as audio ({type(exc).__name__}). Try MP3, WAV or FLAC.")
        st.stop()
    key = hashlib.sha1(data).hexdigest() + repr(sorted(str(cfg).split()))
    issues = run_scan(key, y, sr, cfg, name)

duration = y.shape[-1] / sr
counts = {t: sum(i.type == t for i in issues) for t in COLORS}
c1, c2, c3, c4 = st.columns(4)
c1.metric("Duration", f"{int(duration // 60)}:{int(duration % 60):02d}")
info_types = report_only_types(cfg)
c2.metric("Silence (info)" if "Silence" in info_types else "Silence", counts["Silence"],
          help="Listed for awareness, not counted as a defect (see config.yaml)." if info_types else None)
c3.metric("Clipping", counts["Clipping"])
c4.metric("Volume jumps", counts["Volume jump"])

st.pyplot(waveform(y, sr, issues), width="stretch")
st.audio(data, format=f"audio/{suffix.lstrip('.')}")

st.subheader("Issue log")
if not issues:
    st.success("No issues flagged with the current thresholds.")
else:
    rows = [i.as_row() for i in issues]
    table = pd.DataFrame({
        "ID": [f"AQA-{n:03d}" for n in range(1, len(rows) + 1)],
        "Type": [r["type"] for r in rows],
        "Start": [r["start"] for r in rows],
        "End": [r["end"] for r in rows],
        "Duration (s)": [r["duration_s"] for r in rows],
        "Severity": [r["severity"] for r in rows],
        "Counts as defect": ["No (info)" if r["type"] in info_types else "Yes" for r in rows],
        "Measured": [f"{r['value']:g} {r['unit']}" for r in rows],
        "Detail": [r["detail"] for r in rows],
    })
    st.dataframe(table, hide_index=True, width="stretch")

    excel = issue_log_bytes(issues, {name: duration}, cfg=cfg)
    st.download_button("Download Excel issue log", excel,
                       file_name=f"{Path(name).stem}_issue_log.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       type="primary")

    st.subheader("Listen to each flag")
    st.caption("Each clip includes 2 s before and after the flagged region. "
               "Decide by ear whether it is a real defect.")
    pages = (len(issues) - 1) // PAGE_SIZE + 1
    page = st.number_input("Page", 1, pages, 1) if pages > 1 else 1
    for n, issue in enumerate(issues[(page - 1) * PAGE_SIZE: page * PAGE_SIZE], start=(page - 1) * PAGE_SIZE + 1):
        left, right = st.columns([2, 3])
        r = issue.as_row()
        left.markdown(
            f"<div class='flag-head'><span style='color:{COLORS[issue.type]}'>&#9632;</span> "
            f"AQA-{n:03d} &middot; {issue.type} &middot; {issue.severity}</div>"
            f"<div class='flag-meta'>{r['start']} to {r['end']} &middot; {issue.detail}</div>",
            unsafe_allow_html=True)
        right.audio(clip_wav(y, sr, issue.start_s, issue.end_s), format="audio/wav")

with st.expander("How the detectors work"):
    st.markdown(
        "- **Silence**: 50 ms RMS frames below the silence gate for at least the minimum "
        "duration. Padding before the first word and after the last word is ignored.\n"
        "- **Clipping**: runs of consecutive samples at or above 0.99 of full scale, checked on "
        "every channel. Runs within 250 ms are merged into one event.\n"
        "- **Volume jump**: each 400 ms window is compared with the median level of the speech in "
        "the previous 3.2 s. A change larger than the threshold that lasts 2 or more windows is flagged.\n\n"
        "A flag is a candidate, not a verdict: a dramatic pause or a shouted line can be intentional."
    )
