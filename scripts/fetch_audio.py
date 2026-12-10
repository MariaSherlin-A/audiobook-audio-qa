"""Download the LibriVox chapters listed in a sources CSV.

    python scripts/fetch_audio.py                                  # data/sources.csv -> data/audio/
    python scripts/fetch_audio.py data/validation_sources.csv data/validation_audio
"""

from __future__ import annotations

import csv
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    sources = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "sources.csv"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "audio"
    out.mkdir(parents=True, exist_ok=True)
    with open(sources, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        target = out / row["file"]
        if target.exists():
            print(f"have  {row['file']}")
            continue
        print(f"get   {row['file']}")
        req = urllib.request.Request(row["source_url"], headers={"User-Agent": "audiobook-audio-qa"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(target, "wb") as fh:
            fh.write(resp.read())
    print(f"{len(rows)} chapters in {out}")


if __name__ == "__main__":
    main()
