"""Download the LibriVox chapters listed in data/sources.csv into data/audio/.

    python scripts/fetch_audio.py
"""

from __future__ import annotations

import csv
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    out = ROOT / "data" / "audio"
    out.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "data" / "sources.csv", encoding="utf-8") as fh:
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
