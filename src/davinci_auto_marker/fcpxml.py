"""FCPXML 1.9+ marker export for Resolve, Final Cut Pro, and Premiere."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from .detection import Analysis
from .markers import TimelineMarker
from .timecode import TimecodeRate, frame_duration, seconds_to_frames

FCPXML_VERSION = "1.9"


def _fraction_time(value: Fraction) -> str:
    if value.denominator == 1:
        return f"{value.numerator}s"
    return f"{value.numerator}/{value.denominator}s"


def _time_from_frames(frames: int, fps: float) -> str:
    return _fraction_time(Fraction(frames) * frame_duration(fps))


_FCP_FORMAT_SUFFIX = {
    23.976: "2398",
    24.0: "24",
    25.0: "25",
    29.97: "2997",
    30.0: "30",
    50.0: "50",
    59.94: "5994",
    60.0: "60",
}


def _format_name(fps: float) -> str:
    rate = TimecodeRate.from_fps(fps)
    return f"FFVideoFormat1080p{_FCP_FORMAT_SUFFIX[rate.fps]}"


def build_fcpxml(
    analysis: Analysis,
    markers: list[TimelineMarker],
    fps: float,
    start_tc: str = "01:00:00:00",
) -> str:
    """Render an FCPXML 1.9 document with clip-attached markers."""
    rate = TimecodeRate.from_fps(fps)
    stem = analysis.audio_path.stem
    source_frames = max(1, seconds_to_frames(analysis.source_duration, rate.fps))
    slice_start_frames = seconds_to_frames(analysis.slice_start, rate.fps)
    duration_frames = max(1, seconds_to_frames(analysis.duration, rate.fps))
    start_frames = rate.timecode_to_frames(start_tc)

    root = ET.Element("fcpxml", {"version": FCPXML_VERSION})
    resources = ET.SubElement(root, "resources")
    ET.SubElement(
        resources,
        "format",
        {
            "id": "r1",
            "name": _format_name(rate.fps),
            "frameDuration": _fraction_time(frame_duration(rate.fps)),
            "width": "1920",
            "height": "1080",
        },
    )
    ET.SubElement(
        resources,
        "asset",
        {
            "id": "r2",
            "name": stem,
            "src": analysis.audio_path.resolve().as_uri(),
            "start": "0s",
            "duration": _time_from_frames(source_frames, rate.fps),
            "hasAudio": "1",
            "audioSources": "1",
            "audioChannels": "2",
            "audioRate": str(analysis.sample_rate),
        },
    )

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", {"name": f"{stem} Beats"})
    project = ET.SubElement(event, "project", {"name": f"{stem} Beats"})
    sequence = ET.SubElement(
        project,
        "sequence",
        {
            "format": "r1",
            "duration": _time_from_frames(duration_frames, rate.fps),
            "tcStart": _time_from_frames(start_frames, rate.fps),
            "tcFormat": "DF" if rate.drop_frame else "NDF",
        },
    )
    spine = ET.SubElement(sequence, "spine")
    asset_clip = ET.SubElement(
        spine,
        "asset-clip",
        {
            "ref": "r2",
            "offset": "0s",
            "start": _time_from_frames(slice_start_frames, rate.fps),
            "duration": _time_from_frames(duration_frames, rate.fps),
            "name": stem,
            "audioRole": "music",
        },
    )

    for marker in markers:
        # Markers are clip-local in FCPXML: 0 is the asset-clip's source in-point.
        marker_start = seconds_to_frames(marker.time, rate.fps)
        marker_element = ET.SubElement(
            asset_clip,
            "marker",
            {
                "start": _time_from_frames(marker_start, rate.fps),
                "duration": _time_from_frames(1, rate.fps),
                "value": marker.name,
            },
        )
        note = ET.SubElement(marker_element, "note")
        note.text = f"davinci-auto-marker:{marker.color}:{marker.section}"

    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n{body}\n'


def write_fcpxml(
    path: str | Path,
    analysis: Analysis,
    markers: list[TimelineMarker],
    fps: float,
    start_tc: str = "01:00:00:00",
) -> Path:
    """Write an FCPXML file and return it."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        build_fcpxml(analysis, markers, fps, start_tc), encoding="utf-8"
    )
    return destination
