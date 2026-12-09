"""Rich terminal rendering for the davinci-auto-marker CLI."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .detection import SECTION_LABELS, Analysis
from .markers import COLOR_BLUE, COLOR_RED, COLOR_YELLOW, TimelineMarker
from .timecode import TimecodeRate

_LEVELS = " ▁▂▃▄▅▆▇█"
_MARKER_CHARS = {COLOR_RED: "▼", COLOR_YELLOW: "▴", COLOR_BLUE: "·"}
_MARKER_RANK = {" ": 0, COLOR_BLUE: 1, COLOR_YELLOW: 2, COLOR_RED: 3}
_MARKER_STYLES = {
    COLOR_RED: "bold red",
    COLOR_YELLOW: "bold yellow",
    COLOR_BLUE: "cyan",
}


def _resample(values: tuple[float, ...], width: int) -> np.ndarray:
    if not values:
        return np.zeros(width)
    source = np.asarray(values, dtype=float)
    positions = np.linspace(0, source.size - 1, width)
    return np.interp(positions, np.arange(source.size), source)


def render_timeline(
    analysis: Analysis,
    markers: list[TimelineMarker],
    width: int = 80,
) -> list[str]:
    """Return an energy sparkline plus a lane showing beat and drop positions."""
    width = max(20, width)
    curve = _resample(analysis.energy_curve, width)
    energy_line = "".join(
        _LEVELS[
            min(
                len(_LEVELS) - 1,
                max(0, int(round(value * (len(_LEVELS) - 1)))),
            )
        ]
        for value in curve
    )

    lane = [" "] * width
    if analysis.duration > 0:
        for marker in markers:
            column = min(
                width - 1,
                max(0, int(marker.time / analysis.duration * (width - 1))),
            )
            if _MARKER_RANK[marker.color] >= _MARKER_RANK.get(lane[column], 0):
                lane[column] = marker.color
    marker_line = "".join(
        _MARKER_CHARS.get(cell, " ") if cell in _MARKER_CHARS else cell for cell in lane
    )
    return [energy_line, marker_line]


def timeline_text(
    analysis: Analysis,
    markers: list[TimelineMarker],
    width: int = 80,
) -> Text:
    """Build a colourised two-line timeline for rich output."""
    width = max(20, width)
    curve = _resample(analysis.energy_curve, width)
    text = Text()
    for value in curve:
        index = min(
            len(_LEVELS) - 1,
            max(0, int(round(value * (len(_LEVELS) - 1)))),
        )
        text.append(_LEVELS[index], style="cyan" if index > 0 else "dim")
    text.append("\n")

    cells: list[str | None] = [None] * width
    if analysis.duration > 0:
        for marker in markers:
            column = min(
                width - 1,
                max(0, int(marker.time / analysis.duration * (width - 1))),
            )
            if _MARKER_RANK[marker.color] >= _MARKER_RANK.get(cells[column] or " ", 0):
                cells[column] = marker.color

    for cell in cells:
        if cell is None:
            text.append(" ")
        else:
            text.append(_MARKER_CHARS[cell], style=_MARKER_STYLES.get(cell, "dim"))
    return text


def _section_breakdown(analysis: Analysis) -> str:
    parts = [
        f"{label} {analysis.section_counts.get(label, 0)}" for label in SECTION_LABELS
    ]
    return " · ".join(parts)


def _is_full_slice(analysis: Analysis) -> bool:
    return abs(analysis.slice_end - analysis.source_duration) < 1e-6


def print_summary(
    console: Console,
    analysis: Analysis,
    markers: list[TimelineMarker],
    fmt: str,
    output: Path,
    fps: float,
    start_tc: str,
    video_placeholders: bool = False,
    width: int = 80,
) -> None:
    rate = TimecodeRate.from_fps(fps)
    display_start = rate.frames_to_timecode(rate.timecode_to_frames(start_tc))
    table = Table(
        title="davinci-auto-marker", show_header=False, box=None, pad_edge=False
    )
    table.add_column("field", style="dim", no_wrap=True)
    table.add_column("value", overflow="fold")
    table.add_row("Source", escape(str(analysis.audio_path)))
    table.add_row("Detected BPM", f"{analysis.tempo:.2f}")
    table.add_row("Effective BPM", f"{analysis.effective_bpm:.2f}")
    table.add_row("Timecode", f"{rate.label} · start {display_start}")
    table.add_row(
        "Mode",
        "adaptive"
        if analysis.mode == "adaptive"
        else f"fixed (division {analysis.division})",
    )
    table.add_row("Markers", str(len(markers)))
    table.add_row("Sections", _section_breakdown(analysis))
    if analysis.slice_start > 0 or not _is_full_slice(analysis):
        table.add_row(
            "Trim",
            f"{analysis.slice_start:.3f}s – {analysis.slice_end:.3f}s "
            f"({analysis.duration:.3f}s)",
        )
    table.add_row("Format", fmt.upper())
    if fmt == "otio" and video_placeholders:
        table.add_row("Video", "placeholder slugs on V1")
    table.add_row("Output", escape(str(output.resolve())))
    console.print(table)

    console.print(
        Panel(
            timeline_text(analysis, markers, width),
            title="Energy timeline",
            subtitle="▼ drop  ▴ downbeat/build-up  · beat",
            border_style="dim",
        )
    )

    if analysis.suggested_half_time:
        console.print(
            "[yellow]BPM is above 145; consider [bold]--half-time[/bold] "
            "for a calmer marker grid.[/yellow]"
        )
