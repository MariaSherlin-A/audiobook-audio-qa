"""Synthetic test signals written to real WAV files.

"Speech" here is noise shaped by a 4 Hz syllable envelope with short breath
pauses, at about -30 dBFS RMS, like narration. Each fixture adds one known defect.
"""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

SR = 22050


def speech_like(seconds: float, seed: int = 0, level_db: float = -30.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    envelope = 0.25 + 0.75 * np.abs(np.sin(2 * np.pi * 2.0 * t))  # ~4 syllables/s
    envelope[(t % 3.0) > 2.6] = 0.0  # 0.4 s breath pause every 3 s
    y = rng.standard_normal(t.size) * envelope
    y *= 10 ** (level_db / 20) / np.sqrt(np.mean(y**2))
    return y + room_tone(seconds, seed + 100)


def room_tone(seconds: float, seed: int = 1, level_db: float = -70.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_normal(int(seconds * SR)) * 10 ** (level_db / 20)


def _write(path, y) -> str:
    sf.write(path, np.asarray(y, dtype=np.float32).T, SR, subtype="FLOAT")
    return str(path)


@pytest.fixture
def clean_wav(tmp_path):
    """Control: 20 s of steady narration, no defects."""
    return _write(tmp_path / "clean.wav", speech_like(20, seed=1))


@pytest.fixture
def gap_wav(tmp_path):
    """A 4 s dead-air gap starting at 8.0 s."""
    y = np.concatenate([speech_like(8, seed=2), room_tone(4), speech_like(8, seed=3)])
    return _write(tmp_path / "gap.wav", y)


@pytest.fixture
def clipped_wav(tmp_path):
    """A 0.2 s burst at 10.0 s driven past full scale and hard-limited to +/-1."""
    y = speech_like(20, seed=4)
    t = np.arange(int(0.2 * SR)) / SR
    start = int(10.0 * SR)
    y[start:start + t.size] += np.clip(2.0 * np.sin(2 * np.pi * 220 * t), -1, 1)
    return _write(tmp_path / "clipped.wav", np.clip(y, -1.0, 1.0))


@pytest.fixture
def jump_wav(tmp_path):
    """Level steps up by +12 dB at 10.0 s and stays there (a mismatched punch-in)."""
    y = np.concatenate([speech_like(10, seed=5), speech_like(10, seed=6) * 10 ** (12 / 20)])
    return _write(tmp_path / "jump.wav", y)


@pytest.fixture
def padded_wav(tmp_path):
    """Clean narration with 2 s of head and 5 s of tail room tone (allowed padding)."""
    y = np.concatenate([room_tone(2), speech_like(15, seed=7), room_tone(5)])
    return _write(tmp_path / "padded.wav", y)


@pytest.fixture
def stereo_one_channel_clipped_wav(tmp_path):
    """Stereo: left is clean, right clips at 5.0 s. A mono mix would hide it."""
    left = speech_like(10, seed=8)
    right = speech_like(10, seed=9)
    t = np.arange(int(0.1 * SR)) / SR
    start = int(5.0 * SR)
    right[start:start + t.size] = np.clip(1.6 * np.sin(2 * np.pi * 180 * t), -1, 1)
    return _write(tmp_path / "stereo.wav", np.vstack([left, right]))
