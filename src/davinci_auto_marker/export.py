"""Output-format dispatch for davinci-auto-marker."""

from __future__ import annotations

from pathlib import Path

from .detection import Analysis
from .edl import write_edl
from .fcpxml import write_fcpxml
from .markers import TimelineMarker
from .otio_export import write_otio

FORMATS: tuple[str, ...] = ("edl", "otio", "fcpxml")
EXTENSIONS: dict[str, str] = {
    "edl": ".edl",
    "otio": ".otio",
    "fcpxml": ".fcpxml",
}


def default_output_path(audio_path: str | Path, fmt: str) -> Path:
    return Path(f"{Path(audio_path).stem}_beats{EXTENSIONS[fmt]}")


def export_timeline(
    fmt: str,
    path: str | Path,
    analysis: Analysis,
    markers: list[TimelineMarker],
    fps: float,
    start_tc: str = "01:00:00:00",
    video_placeholders: bool = False,
) -> Path:
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}; choose one of {FORMATS}")
    title = f"{analysis.audio_path.stem} Beats"

    if fmt == "edl":
        return write_edl(path, title, markers, fps, start_tc)
    if fmt == "otio":
        return write_otio(
            path,
            analysis,
            markers,
            fps,
            start_tc,
            video_placeholders=video_placeholders,
        )
    return write_fcpxml(path, analysis, markers, fps, start_tc)
