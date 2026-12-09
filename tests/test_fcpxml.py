from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from davinci_auto_marker.detection import analyse
from davinci_auto_marker.fcpxml import _format_name, write_fcpxml
from davinci_auto_marker.markers import build_markers
from davinci_auto_marker.timecode import seconds_to_frames


def _parse(path: Path) -> ET.Element:
    return ET.parse(path).getroot()


def test_fcpxml_structure_and_markers(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=6.0)
    analysis = analyse(audio, division=1, mode="fixed")
    markers = build_markers(analysis)
    destination = tmp_path / "markers.fcpxml"

    write_fcpxml(destination, analysis, markers, 30.0, "01:00:00:00")
    root = _parse(destination)

    assert root.tag == "fcpxml"
    assert root.attrib["version"] == "1.9"

    fmt = root.find(".//format")
    assert fmt is not None
    assert fmt.attrib["frameDuration"] == "1/30s"

    asset = root.find(".//asset")
    assert asset is not None
    assert asset.attrib["src"].endswith("click.wav")
    assert asset.attrib["hasAudio"] == "1"

    sequence = root.find(".//sequence")
    assert sequence is not None
    assert sequence.attrib["tcFormat"] == "NDF"
    assert sequence.attrib["tcStart"] == "3600s"

    markers_xml = root.findall(".//marker")
    assert len(markers_xml) == len(markers)
    assert markers_xml[0].attrib["duration"] == "1/30s"
    assert markers_xml[0].attrib["value"] == markers[0].name

    note = markers_xml[0].find("note")
    assert note is not None
    assert note.text is not None
    assert note.text.startswith("davinci-auto-marker:")

    expected_time = Fraction(seconds_to_frames(markers[0].time, 30.0), 30)
    expected_text = (
        f"{expected_time.numerator}s"
        if expected_time.denominator == 1
        else f"{expected_time.numerator}/{expected_time.denominator}s"
    )
    assert markers_xml[0].attrib["start"] == expected_text


def test_fcpxml_drop_frame_metadata(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=4.0)
    analysis = analyse(audio, division=2, mode="fixed")
    markers = build_markers(analysis)
    destination = tmp_path / "drop.fcpxml"

    write_fcpxml(destination, analysis, markers, 29.97, "01:00:00;00")
    root = _parse(destination)

    fmt = root.find(".//format")
    assert fmt is not None
    assert fmt.attrib["frameDuration"] == "1001/30000s"

    sequence = root.find(".//sequence")
    assert sequence is not None
    assert sequence.attrib["tcFormat"] == "DF"
    # 01:00:00;00 is frame 107892 at 29.97 DF; expressed exactly in seconds.
    assert sequence.attrib["tcStart"] == "8999991/2500s"

    markers_xml = root.findall(".//marker")
    assert len(markers_xml) == len(markers)
    assert markers_xml[0].attrib["duration"] == "1001/30000s"


def test_fcpxml_23976_is_non_drop(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=2.0)
    analysis = analyse(audio, division=4, mode="fixed")
    markers = build_markers(analysis)
    destination = tmp_path / "23976.fcpxml"

    write_fcpxml(destination, analysis, markers, 23.976, "01:00:00:00")
    root = _parse(destination)

    fmt = root.find(".//format")
    assert fmt is not None
    assert fmt.attrib["frameDuration"] == "1001/24000s"

    sequence = root.find(".//sequence")
    assert sequence is not None
    assert sequence.attrib["tcFormat"] == "NDF"


def test_fcpxml_empty_markers_still_valid(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=2.0)
    analysis = analyse(audio, division=1, mode="fixed")
    destination = tmp_path / "empty.fcpxml"

    write_fcpxml(destination, analysis, [], 25.0)
    root = _parse(destination)

    assert root.find(".//asset-clip") is not None
    assert root.findall(".//marker") == []
    sequence = root.find(".//sequence")
    assert sequence is not None
    assert sequence.attrib["tcFormat"] == "NDF"


@pytest.mark.parametrize(
    ("fps", "frame_duration"),
    [
        (23.976, "1001/24000s"),
        (24.0, "1/24s"),
        (25.0, "1/25s"),
        (29.97, "1001/30000s"),
        (30.0, "1/30s"),
        (50.0, "1/50s"),
        (59.94, "1001/60000s"),
        (60.0, "1/60s"),
    ],
)
def test_fcpxml_frame_durations(
    click_track, tmp_path: Path, fps: float, frame_duration: str
) -> None:
    audio = click_track(seconds=2.0)
    analysis = analyse(audio, division=4, mode="fixed")
    markers = build_markers(analysis)
    destination = tmp_path / f"rate-{fps}.fcpxml"

    write_fcpxml(destination, analysis, markers, fps)
    fmt = _parse(destination).find(".//format")
    assert fmt is not None
    assert fmt.attrib["frameDuration"] == frame_duration


def test_fcpxml_markers_are_clip_local_when_trimmed(
    click_track, tmp_path: Path
) -> None:
    audio = click_track(seconds=6.0)
    analysis = analyse(audio, division=1, mode="fixed", start=1.0, end=4.0)
    markers = build_markers(analysis)
    destination = tmp_path / "trimmed.fcpxml"

    write_fcpxml(destination, analysis, markers, 30.0, "01:00:00:00")
    root = _parse(destination)

    asset_clip = root.find(".//asset-clip")
    assert asset_clip is not None
    assert asset_clip.attrib["start"] != "0s"

    marker = root.find(".//marker")
    assert marker is not None
    expected = Fraction(seconds_to_frames(markers[0].time, 30.0), 30)
    expected_text = (
        f"{expected.numerator}s"
        if expected.denominator == 1
        else f"{expected.numerator}/{expected.denominator}s"
    )
    assert marker.attrib["start"] == expected_text


@pytest.mark.parametrize(
    ("fps", "name"),
    [
        (23.976, "FFVideoFormat1080p2398"),
        (24.0, "FFVideoFormat1080p24"),
        (29.97, "FFVideoFormat1080p2997"),
        (59.94, "FFVideoFormat1080p5994"),
    ],
)
def test_fcpxml_format_names(fps: float, name: str) -> None:
    assert _format_name(fps) == name
