from __future__ import annotations

from pathlib import Path

import opentimelineio as otio

from davinci_auto_marker.detection import analyse
from davinci_auto_marker.markers import OTIO_COLORS, build_markers
from davinci_auto_marker.otio_export import write_otio
from davinci_auto_marker.timecode import seconds_to_frames


def test_otio_has_audio_clip_markers(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=6.0)
    analysis = analyse(audio, division=1, mode="fixed")
    markers = build_markers(analysis)
    destination = tmp_path / "markers.otio"

    write_otio(destination, analysis, markers, 30.0, "01:00:00:00")
    timeline = otio.adapters.read_from_file(str(destination))

    assert timeline.name == "click Beats"
    assert timeline.global_start_time.value == 108000
    assert len(timeline.tracks) == 1

    track = timeline.tracks[0]
    assert track.name == "A1"
    assert track.kind == otio.schema.TrackKind.Audio
    clip = track[0]
    assert isinstance(clip, otio.schema.Clip)
    assert len(clip.markers) == len(markers)

    first = clip.markers[0]
    assert first.name == markers[0].name
    assert first.marked_range.duration.value == 1
    expected_start = seconds_to_frames(analysis.slice_start, 30.0) + seconds_to_frames(
        markers[0].time, 30.0
    )
    assert first.marked_range.start_time.value == expected_start
    assert first.color == getattr(
        otio.schema.MarkerColor, OTIO_COLORS[markers[0].color]
    )


def test_otio_video_placeholders(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=6.0)
    analysis = analyse(audio, division=2, mode="fixed")
    markers = build_markers(analysis)
    destination = tmp_path / "placeholders.otio"

    write_otio(
        destination,
        analysis,
        markers,
        30.0,
        video_placeholders=True,
    )
    timeline = otio.adapters.read_from_file(str(destination))

    assert [track.name for track in timeline.tracks] == ["V1", "A1"]
    video = timeline.tracks[0]
    assert video.kind == otio.schema.TrackKind.Video
    assert len(video) >= 2
    assert all(isinstance(item, otio.schema.Clip) for item in video)
    assert video.duration().value >= 1


def test_otio_trimmed_source_range(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=8.0)
    analysis = analyse(audio, division=1, mode="fixed", start=2.0, end=6.0)
    markers = build_markers(analysis)
    destination = tmp_path / "trim.otio"

    write_otio(destination, analysis, markers, 24.0)
    timeline = otio.adapters.read_from_file(str(destination))
    clip = timeline.tracks[0][0]

    assert clip.source_range.start_time.value == seconds_to_frames(2.0, 24.0)
    assert clip.source_range.duration.value == seconds_to_frames(4.0, 24.0)
    assert clip.markers[0].marked_range.start_time.value >= seconds_to_frames(2.0, 24.0)
