"""Load detector thresholds from config.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"


def _strip_reasons(node: Any) -> Any:
    """Drop the human-readable *_reason keys so detectors only see numbers."""
    if isinstance(node, dict):
        return {k: _strip_reasons(v) for k, v in node.items() if not k.endswith("_reason")}
    return node


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as fh:
        return _strip_reasons(yaml.safe_load(fh))


def load_reasons(path: str | Path | None = None) -> dict[str, str]:
    """Flat {"section.key": reason} map, used for the docs and the app."""
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    out: dict[str, str] = {}
    for section, values in raw.items():
        for key, value in values.items():
            if key.endswith("_reason"):
                out[f"{section}.{key[: -len('_reason')]}"] = " ".join(str(value).split())
    return out
