from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf


def _write_click_track(
    path: Path, bpm: float = 120.0, seconds: float = 8.0, sample_rate: int = 22050
) -> Path:
    total = int(sample_rate * seconds)
    samples = np.zeros(total, dtype=np.float32)
    click_length = int(0.02 * sample_rate)
    envelope = np.exp(-np.linspace(0.0, 8.0, click_length)).astype(np.float32)
    for beat in np.arange(0.0, seconds, 60.0 / bpm):
        start = int(round(beat * sample_rate))
        stop = min(total, start + click_length)
        samples[start:stop] += 0.9 * envelope[: stop - start]
    sf.write(path, samples, sample_rate)
    return path


def _write_dynamic_track(path: Path, sample_rate: int = 22050) -> Path:
    bpm = 120.0
    seconds = 24.0
    total = int(sample_rate * seconds)
    samples = np.zeros(total, dtype=np.float32)
    rng = np.random.default_rng(42)
    samples += rng.normal(0.0, 0.002, total).astype(np.float32)

    sections = [
        (0.0, 4.0, "intro", 0.08),
        (4.0, 8.0, "buildup", None),
        (8.0, 16.0, "drop", 0.95),
        (16.0, 20.0, "breakdown", 0.08),
        (20.0, 24.0, "drop", 0.9),
    ]
    pad_levels = {"intro": 0.02, "buildup": 0.08, "drop": 0.25, "breakdown": 0.02}
    for start, stop, name, _ in sections:
        t = np.arange(int(start * sample_rate), int(stop * sample_rate)) / sample_rate
        pad = pad_levels[name] * np.sin(2 * np.pi * 110.0 * t)
        samples[int(start * sample_rate) : int(stop * sample_rate)] += pad.astype(
            np.float32
        )

    click_length = int(0.03 * sample_rate)
    envelope = np.exp(-np.linspace(0.0, 10.0, click_length)).astype(np.float32)
    for beat in np.arange(0.0, seconds, 60.0 / bpm):
        amplitude = 0.08
        for start, stop, name, level in sections:
            if start <= beat < stop:
                if name == "buildup":
                    ratio = (beat - start) / (stop - start)
                    amplitude = 0.12 + 0.35 * ratio
                else:
                    amplitude = float(level)
                break
        index = int(round(beat * sample_rate))
        end = min(total, index + click_length)
        samples[index:end] += amplitude * envelope[: end - index]

    samples = samples / np.max(np.abs(samples)) * 0.95
    sf.write(path, samples, sample_rate)
    return path


@pytest.fixture
def click_track(tmp_path: Path):
    def make(bpm: float = 120.0, seconds: float = 8.0, name: str = "click.wav") -> Path:
        return _write_click_track(tmp_path / name, bpm=bpm, seconds=seconds)

    return make


@pytest.fixture
def dynamic_track(tmp_path: Path) -> Path:
    return _write_dynamic_track(tmp_path / "dynamic.wav")
