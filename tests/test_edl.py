from __future__ import annotations

import re
from pathlib import Path

import pytest

from davinci_auto_marker.detection import Analysis, BeatInfo
from davinci_auto_marker.edl import build_edl, write_edl
from davinci_auto_marker.markers import (
    COLOR_BLUE,
    COLOR_RED,
    COLOR_YELLOW,
    build_markers,
)
from davinci_auto_marker.timecode import TimecodeRate

EVENT_RE = re.compile(
    r"^(?P<number>\d{3,})  (?P<reel>\S+)\s+(?P<track>\S+)\s+"
    r"(?P<transition>\S+)\s+(?P<src_in>\d{2}:\d{2}:\d{2}[:;]\d{2}) "
    r"(?P<src_out>\d{2}:\d{2}:\d{2}[:;]\d{2}) "
    r"(?P<rec_in>\d{2}:\d{2}:\d{2}[:;]\d{2}) "
    r"(?P<rec_out>\d{2}:\d{2}:\d{2}[:;]\d{2})$"
)
MARKER_RE = re.compile(
    r"^\* \|C:(?P<color>ResolveColor(?:Red|Yellow|Blue)) "
    r"\|M:(?P<name>.+) \|D:1$"
)


def make_analysis() -> Analysis:
    beats = (
        BeatInfo(
            index=0,
            time=0.0,
            energy=0.9,
            flux=0.9,
            contrast=0.8,
            is_downbeat=True,
            section="drop",
            is_drop_entry=True,
            is_section_change=True,
            high_energy=True,
        ),
        BeatInfo(
            index=1,
            time=0.5,
            energy=0.9,
            flux=0.8,
            contrast=0.7,
            is_downbeat=False,
            section="drop",
            is_drop_entry=False,
            is_section_change=False,
            high_energy=True,
        ),
        BeatInfo(
            index=2,
            time=1.0,
            energy=0.5,
            flux=0.5,
            contrast=0.5,
            is_downbeat=False,
            section="buildup",
            is_drop_entry=False,
            is_section_change=True,
            high_energy=False,
        ),
        BeatInfo(
            index=4,
            time=1.5,
            energy=0.3,
            flux=0.3,
            contrast=0.3,
            is_downbeat=True,
            section="breakdown",
            is_drop_entry=False,
            is_section_change=True,
            high_energy=False,
        ),
        BeatInfo(
            index=5,
            time=2.0,
            energy=0.2,
            flux=0.2,
            contrast=0.2,
            is_downbeat=False,
            section="breakdown",
            is_drop_entry=False,
            is_section_change=False,
            high_energy=False,
        ),
    )
    return Analysis(
        audio_path=Path("/tmp/song.wav"),
        tempo=120.0,
        effective_bpm=120.0,
        sample_rate=44100,
        duration=3.0,
        source_duration=3.0,
        slice_start=0.0,
        slice_end=3.0,
        detected_beat_count=6,
        grid_beat_count=6,
        beats=beats,
        section_counts={"intro": 0, "buildup": 1, "drop": 2, "breakdown": 2},
        energy_curve=(0.2, 0.6, 0.9, 0.5, 0.3),
    )


def test_marker_colors_and_names() -> None:
    markers = build_markers(make_analysis())

    assert [marker.color for marker in markers] == [
        COLOR_RED,
        COLOR_RED,
        COLOR_YELLOW,
        COLOR_YELLOW,
        COLOR_BLUE,
    ]
    assert [marker.name for marker in markers] == [
        "Drop In",
        "Drop / Chorus",
        "Build-up",
        "Downbeat",
        "Beat 5",
    ]


def test_non_drop_edl_structure() -> None:
    markers = build_markers(make_analysis())
    lines = build_edl("song Beats", markers, 30.0).splitlines()

    assert lines[0] == "TITLE: song Beats"
    assert lines[1] == "FCM: NON-DROP FRAME"
    assert lines[2] == ""

    events = [line for line in lines if EVENT_RE.match(line)]
    assert len(events) == len(markers)
    assert all(";" not in event for event in events)
    assert events[0].split()[-4:] == [
        "01:00:00:00",
        "01:00:00:01",
        "01:00:00:00",
        "01:00:00:01",
    ]
    assert events[1].split()[-4:] == [
        "01:00:00:15",
        "01:00:00:16",
        "01:00:00:15",
        "01:00:00:16",
    ]

    marker_lines = [line for line in lines if line.startswith("* ")]
    assert len(marker_lines) == len(markers)
    assert marker_lines[0] == "* |C:ResolveColorRed |M:Drop In |D:1"
    assert marker_lines[2] == "* |C:ResolveColorYellow |M:Build-up |D:1"
    assert marker_lines[4] == "* |C:ResolveColorBlue |M:Beat 5 |D:1"
    for line in marker_lines:
        assert MARKER_RE.match(line)


def test_drop_frame_edl_structure() -> None:
    markers = build_markers(make_analysis())
    lines = build_edl("song Beats", markers, 29.97).splitlines()

    assert lines[1] == "FCM: DROP FRAME"
    events = [line for line in lines if EVENT_RE.match(line)]
    assert len(events) == len(markers)
    assert all(";" in event for event in events)

    rate = TimecodeRate.from_fps(29.97)
    first = EVENT_RE.match(events[0])
    assert first is not None
    assert first["rec_in"] == "01:00:00;00"
    assert first["rec_out"] == "01:00:00;01"
    assert rate.timecode_to_frames(first["rec_out"]) == (
        rate.timecode_to_frames(first["rec_in"]) + 1
    )


def test_23976_edl_is_non_drop() -> None:
    markers = build_markers(make_analysis())
    lines = build_edl("song Beats", markers, 23.976).splitlines()
    assert lines[1] == "FCM: NON-DROP FRAME"
    assert ";" not in lines[3]
    assert lines[3].split()[6] == "01:00:00:00"


@pytest.mark.parametrize("fps", [24.0, 25.0, 30.0, 50.0, 60.0])
def test_integer_rates_are_non_drop(fps: float) -> None:
    lines = build_edl("song Beats", build_markers(make_analysis()), fps).splitlines()
    assert lines[1] == "FCM: NON-DROP FRAME"
    assert all(";" not in line for line in lines if line.startswith("0"))


def test_empty_marker_list_is_header_only() -> None:
    text = build_edl("empty Beats", [], 30.0)
    assert text == "TITLE: empty Beats\nFCM: NON-DROP FRAME\n\n"


def test_write_edl_creates_parent_and_file(tmp_path: Path) -> None:
    destination = tmp_path / "nested" / "markers.edl"
    written = write_edl(destination, "song Beats", build_markers(make_analysis()), 30.0)
    assert written == destination
    assert destination.exists()
    text = destination.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert text.startswith("TITLE: song Beats\nFCM: NON-DROP FRAME\n\n")
