"""CMX 3600 EDL writer for DaVinci Resolve timeline markers."""

from __future__ import annotations

from pathlib import Path

from .markers import RESOLVE_COLORS, TimelineMarker
from .timecode import TimecodeRate

REEL_NAME = "AX"
TRACK = "V"
TRANSITION = "C"


def build_edl(
    title: str,
    markers: list[TimelineMarker],
    fps: float,
    start_tc: str = "01:00:00:00",
) -> str:
    """Render markers as a drop-frame-aware CMX 3600 EDL."""
    rate = TimecodeRate.from_fps(fps)
    fcm = "DROP FRAME" if rate.drop_frame else "NON-DROP FRAME"
    lines = [f"TITLE: {title}", f"FCM: {fcm}", ""]

    for number, marker in enumerate(markers, start=1):
        record_in = rate.add_seconds(start_tc, marker.time)
        record_out = rate.add_frames(record_in, 1)
        resolve_color = RESOLVE_COLORS[marker.color]
        lines.append(
            f"{number:03d}  {REEL_NAME:<8} {TRACK:<5} {TRANSITION:<8} "
            f"{record_in} {record_out} {record_in} {record_out}"
        )
        lines.append(f"* |C:{resolve_color} |M:{marker.name} |D:1")

    return "\n".join(lines) + "\n"


def write_edl(
    path: str | Path,
    title: str,
    markers: list[TimelineMarker],
    fps: float,
    start_tc: str = "01:00:00:00",
) -> Path:
    """Write the EDL to ``path`` and return it."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(build_edl(title, markers, fps, start_tc), encoding="utf-8")
    return destination
