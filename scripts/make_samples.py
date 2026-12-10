"""Cut short public-domain excerpts for the demo app (each well under 5 MB).

FLAC is used instead of MP3 so the decoded samples (and their peaks) are kept
exactly; re-encoding to MP3 would shift the values the clipping check measures.

    python scripts/make_samples.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aqa.detectors import fmt_time, load_audio  # noqa: E402

# (source file, start s, end s, sample name, what the full-chapter scan flagged here)
# Starts are multiples of 0.4 s so the 400 ms volume windows line up with the full-chapter scan.
EXCERPTS = [
    ("shortstory050_pearloftoledo_ep_64kb.mp3", 84.8, 190, "pearl_of_toledo_excerpt",
     "3 volume-jump flags"),
    ("shortstory050_trimmedlamp_oh_64kb.mp3", 940, 1030, "trimmed_lamp_excerpt",
     "3 volume-jump flags"),
    ("dalyrimple_goes_wrong_fitzgerald_wsc_64kb.mp3", 214.8, 265, "dalyrimple_excerpt",
     "1 clipping flag (3 samples)"),
    ("shortstory050_darkbrowndog_mrp_64kb.mp3", 870, 902, "dark_brown_dog_ending",
     "1 silence flag (3.2 s)"),
]


def main() -> None:
    sources = {r["file"]: r for r in csv.DictReader(open(ROOT / "data/sources.csv", encoding="utf-8"))}
    out = ROOT / "samples"
    out.mkdir(exist_ok=True)
    lines = [
        "# Sample excerpts: attribution",
        "",
        "Short excerpts cut from LibriVox recordings, which are in the public domain.",
        "They are only for the demo app. Full chapters are not stored in this repository.",
        "",
        "| Sample | Story | Author | Reader | Excerpt | Source |",
        "|---|---|---|---|---|---|",
    ]
    for src, a, b, name, note in EXCERPTS:
        y, sr = load_audio(ROOT / "data/audio" / src)
        clip = y[..., int(a * sr):int(b * sr)]
        path = out / f"{name}.flac"
        sf.write(path, clip.T, sr, subtype="PCM_16")
        meta = sources[src]
        size = path.stat().st_size / 1e6
        assert size < 5, f"{path.name} is {size:.1f} MB"
        lines.append(f"| `{path.name}` | {meta['title']} | {meta['author']} | {meta['reader']} | "
                     f"{fmt_time(a)[3:8]}-{fmt_time(b)[3:8]} ({note}) | "
                     f"[{meta['collection']}]({meta['catalog_url']}) |")
        print(f"{path.name:32s} {size:4.2f} MB")
    lines += ["", "LibriVox recordings are public domain in the USA. See https://librivox.org/pages/public-domain/."]
    (out / "ATTRIBUTION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
