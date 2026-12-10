"""Audiobook Audio QA: flag long silences, clipping and sudden volume jumps."""

from aqa.config import load_config
from aqa.detectors import Issue, scan_audio, scan_file

__all__ = ["Issue", "load_config", "scan_audio", "scan_file"]
__version__ = "0.1.0"
