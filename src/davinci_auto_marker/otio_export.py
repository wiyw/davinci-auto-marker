"""OpenTimelineIO export with clip-level markers and optional video slugs."""

from __future__ import annotations

from pathlib import Path

import opentimelineio as otio

from .detection import Analysis
from .markers import OTIO_COLORS, TimelineMarker
from .timecode import TimecodeRate, seconds_to_frames

_OTIO = otio.opentime
_SCHEMA = otio.schema


def _rt(frames: int, fps: float) -> otio.opentime.RationalTime:
    return _OTIO.RationalTime(float(frames), fps)


def _range(
    start_frames: int, duration_frames: int, fps: float
) -> otio.opentime.TimeRange:
    return _OTIO.TimeRange(_rt(start_frames, fps), _rt(duration_frames, fps))


def _audio_clip(
    analysis: Analysis,
    markers: list[TimelineMarker],
    fps: float,
) -> otio.schema.Clip:
    reference = _SCHEMA.ExternalReference(
        target_url=analysis.audio_path.resolve().as_uri(),
        available_range=_range(
            0, seconds_to_frames(analysis.source_duration, fps), fps
        ),
    )
    slice_start = seconds_to_frames(analysis.slice_start, fps)
    clip = _SCHEMA.Clip(
        name=analysis.audio_path.stem,
        media_reference=reference,
        source_range=_range(
            slice_start, seconds_to_frames(analysis.duration, fps), fps
        ),
    )

    for marker in markers:
        marker_start = slice_start + seconds_to_frames(marker.time, fps)
        otio_marker = _SCHEMA.Marker(
            name=marker.name,
            marked_range=_range(marker_start, 1, fps),
            color=getattr(_SCHEMA.MarkerColor, OTIO_COLORS[marker.color]),
        )
        otio_marker.metadata["davinci_auto_marker"] = {
            "section": marker.section,
            "drop_entry": marker.is_drop_entry,
        }
        clip.markers.append(otio_marker)
    return clip


def _video_placeholders(
    analysis: Analysis,
    markers: list[TimelineMarker],
    fps: float,
) -> otio.schema.Track:
    track = _SCHEMA.Track(name="V1", kind=_SCHEMA.TrackKind.Video)
    duration_frames = max(1, seconds_to_frames(analysis.duration, fps))
    cuts = [0]
    for marker in markers:
        frame = min(duration_frames, seconds_to_frames(marker.time, fps))
        if frame > cuts[-1]:
            cuts.append(frame)
    if cuts[-1] < duration_frames:
        cuts.append(duration_frames)

    if len(cuts) == 1:
        track.append(_SCHEMA.Gap(source_range=_range(0, duration_frames, fps)))
        return track

    for index in range(len(cuts) - 1):
        start = cuts[index]
        length = cuts[index + 1] - start
        if length <= 0:
            continue
        if markers:
            section = markers[min(index, len(markers) - 1)].section
        else:
            section = "section"
        clip = _SCHEMA.Clip(
            name=f"{section.title()} {index + 1}",
            media_reference=_SCHEMA.MissingReference(),
            source_range=_range(0, length, fps),
        )
        track.append(clip)
    return track


def write_otio(
    path: str | Path,
    analysis: Analysis,
    markers: list[TimelineMarker],
    fps: float,
    start_tc: str = "01:00:00:00",
    video_placeholders: bool = False,
) -> Path:
    """Write a Resolve-friendly OTIO timeline with markers on the audio clip."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    rate = TimecodeRate.from_fps(fps)
    timeline = _SCHEMA.Timeline(name=f"{analysis.audio_path.stem} Beats")
    timeline.global_start_time = _OTIO.RationalTime(
        float(rate.timecode_to_frames(start_tc)), rate.fps
    )

    if video_placeholders:
        timeline.tracks.append(_video_placeholders(analysis, markers, rate.fps))

    audio_track = _SCHEMA.Track(name="A1", kind=_SCHEMA.TrackKind.Audio)
    audio_track.append(_audio_clip(analysis, markers, rate.fps))
    timeline.tracks.append(audio_track)

    otio.adapters.write_to_file(timeline, str(destination))
    return destination
