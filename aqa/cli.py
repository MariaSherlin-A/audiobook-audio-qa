"""Command line: scan a folder, cut review clips, compute precision from verdicts.

    python -m aqa scan data/audio --out reports/issue_log.xlsx
    python -m aqa clips reports/issue_log.xlsx data/audio --out reports/clips
    python -m aqa precision reports/issue_log.xlsx
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf

from aqa.config import load_config
from aqa.detectors import load_audio, scan_file
from aqa.report import TYPES, precision_table, read_verdicts, report_only_types, write_issue_log

AUDIO_EXT = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}


def _audio_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in AUDIO_EXT)
        elif p.suffix.lower() in AUDIO_EXT:
            files.append(p)
    return files


def _titles(sources: Path) -> dict[str, str]:
    if not sources.exists():
        return {}
    with open(sources, encoding="utf-8") as fh:
        return {r["file"]: f"{r['title']} ({r['reader']})" for r in csv.DictReader(fh)}


def cmd_scan(args) -> int:
    cfg = load_config(args.config)
    files = _audio_files(args.paths)
    if not files:
        print("No audio files found.", file=sys.stderr)
        return 1
    issues, durations = [], {}
    for f in files:
        found, seconds = scan_file(f, cfg)
        issues += found
        durations[f.name] = seconds
        counts = Counter(i.type for i in found)
        print(f"{f.name:55s} {seconds / 60:5.1f} min  " +
              "  ".join(f"{t}: {counts.get(t, 0)}" for t in TYPES))
    out = write_issue_log(issues, durations, args.out, _titles(Path(args.sources)), cfg)
    total = Counter(i.type for i in issues)
    info = report_only_types(cfg)
    defects = sum(n for t, n in total.items() if t not in info)
    print(f"\n{len(files)} files, {sum(durations.values()) / 60:.1f} min, {defects} defect flags: " +
          ", ".join(f"{t} {total.get(t, 0)}" for t in TYPES if t not in info))
    if info:
        print("Report-only (Info sheet): " + ", ".join(f"{t} {total.get(t, 0)}" for t in sorted(info)))
    print(f"Issue log written to {out}")
    return 0


def cmd_clips(args) -> int:
    """Cut every flag (with padding) into its own WAV, named by issue ID, for listening review."""
    df = read_verdicts(args.log)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cache: dict[str, tuple[np.ndarray, int]] = {}
    for _, row in df.iterrows():
        src = Path(args.audio_dir) / row["File"]
        if row["File"] not in cache:
            cache[row["File"]] = load_audio(src)
        y, sr = cache[row["File"]]
        a = max(int((row["Start (s)"] - args.pad) * sr), 0)
        b = int((row["Start (s)"] + row["Duration (s)"] + args.pad) * sr)
        clip = y[..., a:b]
        name = f"{row['ID']}_{row['Type'].replace(' ', '-')}_{row['Start'].replace(':', '-')}.wav"
        sf.write(out / name, clip.T, sr)
    print(f"{len(df)} clips written to {out} (each padded by {args.pad:g} s before and after)")
    return 0


def cmd_precision(args) -> int:
    table = precision_table(read_verdicts(args.log))
    shown = table.copy()
    shown["Precision"] = shown["Precision"].map(lambda v: "not reviewed" if v is None or v != v else f"{v:.1%}")
    shown["Coverage"] = shown["Coverage"].map(lambda v: "" if v is None or v != v else f"{v:.0%}")
    print(shown.to_string(index=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aqa", description="Audiobook audio QA checker")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="scan audio files or folders and write the Excel issue log")
    scan.add_argument("paths", nargs="+")
    scan.add_argument("--out", default="reports/issue_log.xlsx")
    scan.add_argument("--config", default=None, help="thresholds file (default: config.yaml)")
    scan.add_argument("--sources", default="data/sources.csv", help="optional title/reader list")
    scan.set_defaults(func=cmd_scan)

    clips = sub.add_parser("clips", help="cut each flagged region into a WAV for listening review")
    clips.add_argument("log")
    clips.add_argument("audio_dir")
    clips.add_argument("--out", default="reports/clips")
    clips.add_argument("--pad", type=float, default=2.0, help="seconds of context on each side")
    clips.set_defaults(func=cmd_clips)

    prec = sub.add_parser("precision", help="precision per type from the Real/False verdicts")
    prec.add_argument("log")
    prec.set_defaults(func=cmd_precision)

    args = parser.parse_args(argv)
    return args.func(args)
