from __future__ import annotations

from davinci_auto_marker.detection import analyse
from davinci_auto_marker.markers import (
    COLOR_BLUE,
    COLOR_RED,
    COLOR_YELLOW,
    TimelineMarker,
    build_markers,
)
from davinci_auto_marker.render import render_timeline, timeline_text

_LEVELS = set(" ▁▂▃▄▅▆▇█")


def test_render_timeline_lengths_and_levels(click_track) -> None:
    analysis = analyse(click_track(seconds=4.0), division=1)
    markers = build_markers(analysis)

    energy_line, marker_line = render_timeline(analysis, markers, width=48)

    assert len(energy_line) == 48
    assert len(marker_line) == 48
    assert set(energy_line) <= _LEVELS


def test_render_timeline_shows_marker_roles(click_track) -> None:
    analysis = analyse(click_track(seconds=4.0), division=1)
    markers = [
        TimelineMarker(time=0.25, name="Drop", color=COLOR_RED, section="drop"),
        TimelineMarker(time=0.75, name="Build", color=COLOR_YELLOW, section="buildup"),
        TimelineMarker(time=1.25, name="Beat", color=COLOR_BLUE, section="breakdown"),
    ]

    _, marker_line = render_timeline(analysis, markers, width=40)
    assert "▼" in marker_line
    assert "▴" in marker_line
    assert "·" in marker_line

    text = timeline_text(analysis, markers, width=40)
    assert "▼" in text.plain
    assert "▴" in text.plain
    assert "·" in text.plain
