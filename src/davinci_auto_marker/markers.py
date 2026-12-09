"""Translate analysed beats into format-neutral timeline markers."""

from __future__ import annotations

from dataclasses import dataclass

from .detection import Analysis

COLOR_RED = "red"
COLOR_YELLOW = "yellow"
COLOR_BLUE = "blue"

RESOLVE_COLORS = {
    COLOR_RED: "ResolveColorRed",
    COLOR_YELLOW: "ResolveColorYellow",
    COLOR_BLUE: "ResolveColorBlue",
}

OTIO_COLORS = {
    COLOR_RED: "RED",
    COLOR_YELLOW: "YELLOW",
    COLOR_BLUE: "BLUE",
}


@dataclass(frozen=True)
class TimelineMarker:
    """A marker expressed in seconds relative to the analysed slice."""

    time: float
    name: str
    color: str
    section: str
    is_drop_entry: bool = False


def build_markers(analysis: Analysis) -> list[TimelineMarker]:
    """Assign colour and label roles based on musical section context."""
    markers: list[TimelineMarker] = []
    for number, beat in enumerate(analysis.beats, start=1):
        if beat.is_drop:
            color = COLOR_RED
            name = "Drop In" if beat.is_drop_entry else "Drop / Chorus"
        elif beat.is_buildup:
            color = COLOR_YELLOW
            name = "Build-up"
        elif beat.is_downbeat:
            color = COLOR_YELLOW
            name = "Downbeat"
        elif beat.is_section_change:
            color = COLOR_YELLOW
            name = "Section Change"
        else:
            color = COLOR_BLUE
            name = f"Beat {number}"

        markers.append(
            TimelineMarker(
                time=beat.time,
                name=name,
                color=color,
                section=beat.section,
                is_drop_entry=beat.is_drop_entry,
            )
        )
    return markers
