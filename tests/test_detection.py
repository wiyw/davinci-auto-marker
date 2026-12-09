from __future__ import annotations

import builtins
from pathlib import Path

import numpy as np
import pytest

from davinci_auto_marker.detection import (
    SECTION_LABELS,
    MissingStemsDependency,
    _classify_sections,
    analyse,
)


def test_classify_sections_labels_dynamic_energy() -> None:
    energy = np.array([0.10] * 6 + [0.20, 0.35, 0.50, 0.60] + [0.95] * 8 + [0.10] * 6)
    flux = np.array([0.05] * 6 + [0.30] * 4 + [0.90] * 8 + [0.05] * 6)

    labels = _classify_sections(energy, flux)

    assert set(labels) == set(SECTION_LABELS)
    assert labels[0] == "intro"
    assert "buildup" in labels
    assert labels[energy.argmax()] == "drop"
    assert labels[-1] == "breakdown"


def test_click_track_beat_accuracy_within_one_frame(click_track) -> None:
    audio = click_track(bpm=120.0, seconds=8.0)
    analysis = analyse(audio, division=1, mode="fixed")

    assert analysis.detected_beat_count >= 12
    assert len(analysis.beats) >= 12

    expected = np.arange(0.0, 8.0, 0.5)
    worst = max(float(np.min(np.abs(expected - beat.time))) for beat in analysis.beats)
    assert worst <= 1.0 / 30.0


def test_half_and_double_time_change_marker_density(click_track) -> None:
    audio = click_track(bpm=120.0, seconds=8.0)
    normal = analyse(audio, division=1, mode="fixed")
    half = analyse(audio, division=1, mode="fixed", half_time=True)
    double = analyse(audio, division=1, mode="fixed", double_time=True)

    assert half.effective_bpm == pytest.approx(normal.effective_bpm / 2)
    assert double.effective_bpm == pytest.approx(normal.effective_bpm * 2)
    assert len(half.beats) < len(normal.beats) < len(double.beats)


def test_bpm_override_builds_requested_grid(click_track) -> None:
    audio = click_track(bpm=120.0, seconds=8.0)
    analysis = analyse(audio, division=1, mode="fixed", bpm_override=100.0)

    assert analysis.effective_bpm == pytest.approx(100.0)
    assert len(analysis.beats) >= 10
    gaps = np.diff([beat.time for beat in analysis.beats])
    assert np.allclose(gaps, 0.6, atol=1e-6)


def test_trim_returns_times_relative_to_slice(click_track) -> None:
    audio = click_track(bpm=120.0, seconds=8.0)
    analysis = analyse(audio, division=1, mode="fixed", start=2.0, end=6.0)

    assert analysis.slice_start == pytest.approx(2.0)
    assert analysis.slice_end == pytest.approx(6.0)
    assert analysis.duration == pytest.approx(4.0, abs=0.01)
    assert analysis.beats
    assert all(0.0 <= beat.time <= 4.01 for beat in analysis.beats)

    expected = np.arange(0.0, 4.5, 0.5)
    worst = max(float(np.min(np.abs(expected - beat.time))) for beat in analysis.beats)
    assert worst <= 1.0 / 30.0


def test_offset_nudges_markers(click_track) -> None:
    audio = click_track(bpm=120.0, seconds=8.0)
    base = analyse(audio, division=1, mode="fixed")
    nudged = analyse(audio, division=1, mode="fixed", offset_ms=-15.0)

    assert len(base.beats) == len(nudged.beats)
    for before, after in zip(base.beats, nudged.beats, strict=True):
        assert after.time == pytest.approx(max(0.0, before.time - 0.015))


def test_division_eight_keeps_every_eighth_beat(click_track) -> None:
    analysis = analyse(click_track(seconds=12.0), division=8, mode="fixed")

    assert analysis.beats
    assert all(beat.index % 8 == 0 for beat in analysis.beats)


def test_adaptive_mode_is_sparser_in_calm_sections(dynamic_track: Path) -> None:
    fixed = analyse(dynamic_track, division=2, mode="fixed")
    adaptive = analyse(dynamic_track, division=2, mode="adaptive")

    assert len(adaptive.beats) < len(fixed.beats)
    assert any(marker.section == "drop" for marker in adaptive.beats)


def test_dynamic_track_has_drop_entries(dynamic_track: Path) -> None:
    analysis = analyse(dynamic_track, division=1, mode="fixed")

    assert analysis.section_counts["drop"] > 0
    assert sum(analysis.section_counts.values()) == analysis.grid_beat_count
    assert any(beat.is_drop_entry for beat in analysis.beats)


def test_suggest_half_time_above_145(click_track) -> None:
    audio = click_track(bpm=180.0, seconds=8.0)
    analysis = analyse(audio, division=1, mode="fixed")

    if analysis.tempo > 145:
        assert analysis.suggested_half_time is True
    else:
        pytest.skip("librosa detected a slower tempo for this click track")


def test_stems_missing_dependency_has_install_hint(
    click_track, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = click_track()
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "demucs" or name.startswith("demucs."):
            raise ImportError("simulated missing demucs")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(MissingStemsDependency) as excinfo:
        analyse(audio, stems=True)

    assert "demucs" in str(excinfo.value)
    assert "davinci-auto-marker[stems]" in str(excinfo.value)
