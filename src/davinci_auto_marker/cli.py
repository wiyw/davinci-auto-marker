"""Command line entry point for davinci-auto-marker."""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console

from ._version import __version__
from .detection import (
    VALID_DIVISIONS,
    VALID_MODES,
    MissingStemsDependency,
    analyse,
)
from .export import (
    EXTENSIONS,
    FORMATS,
    default_output_path,
    export_timeline,
)
from .markers import build_markers
from .render import print_summary
from .timecode import SUPPORTED_FPS, TimecodeRate, normalize_fps

_TIME_RE = re.compile(r"^\d+(?::\d+){0,2}(?:\.\d+)?$")


def _fps_type(text: str) -> float:
    try:
        value = normalize_fps(float(text))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return value


def _positive_bpm(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("BPM must be a positive number")
    return value


def parse_time_value(text: str) -> float:
    """Parse seconds, MM:SS, or HH:MM:SS into seconds."""
    value = text.strip()
    if not _TIME_RE.match(value):
        raise argparse.ArgumentTypeError(
            f"invalid time {text!r}; use seconds, MM:SS, or HH:MM:SS"
        )
    parts = value.split(":")
    if len(parts) == 1:
        seconds = float(parts[0])
    elif len(parts) == 2:
        minutes, second = parts
        seconds = int(minutes) * 60 + float(second)
    else:
        hours, minutes, second = parts
        seconds = int(hours) * 3600 + int(minutes) * 60 + float(second)

    if not math.isfinite(seconds) or seconds < 0:
        raise argparse.ArgumentTypeError("time must be finite and non-negative")
    if len(parts) > 1 and float(parts[-1]) >= 60:
        raise argparse.ArgumentTypeError("seconds component must be below 60")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    supported = ", ".join(f"{fps:g}" for fps in SUPPORTED_FPS)
    parser = argparse.ArgumentParser(
        prog="davinci-auto-marker",
        description=(
            "Detect musical beats, drops, and sections in an audio file and "
            "export timeline markers for DaVinci Resolve, Final Cut Pro, and "
            "Premiere Pro."
        ),
        epilog=(
            "Examples:\n"
            "  davinci-auto-marker track.wav\n"
            "  davinci-auto-marker track.wav --fps 29.97 --mode adaptive\n"
            "  davinci-auto-marker track.wav --format otio --video-placeholders\n"
            "  davinci-auto-marker track.wav --in 0:32 --out 1:48 --offset-ms -15"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("audio_file", type=Path, help="audio file to analyse")
    parser.add_argument(
        "--format",
        choices=FORMATS,
        default="edl",
        help="export format (default edl)",
    )
    parser.add_argument(
        "--fps",
        type=_fps_type,
        default=30.0,
        metavar="RATE",
        help=f"timeline frame rate (default 30.0; supported: {supported})",
    )
    parser.add_argument(
        "--start-tc",
        default="01:00:00:00",
        metavar="TIMECODE",
        help="timeline start timecode (default 01:00:00:00; DF uses ';')",
    )
    parser.add_argument(
        "--division",
        type=int,
        choices=VALID_DIVISIONS,
        default=2,
        help=(
            "fixed-mode subdivision: 1 beat, 2 half-time, 4 bars, "
            "8 two-bars (default 2)"
        ),
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="fixed",
        help="marker density mode (default fixed)",
    )
    parser.add_argument(
        "--bpm",
        type=_positive_bpm,
        default=None,
        metavar="BPM",
        help="override the detected tempo with a fixed beat grid",
    )
    tempo_group = parser.add_mutually_exclusive_group()
    tempo_group.add_argument(
        "--half-time",
        action="store_true",
        help="halve the marker tempo (useful above 145 BPM)",
    )
    tempo_group.add_argument(
        "--double-time",
        action="store_true",
        help="double the marker tempo by adding midpoint beats",
    )
    parser.add_argument(
        "--in",
        dest="trim_in",
        type=parse_time_value,
        default=0.0,
        metavar="TIME",
        help="analyse/export from this time (seconds, MM:SS, or HH:MM:SS)",
    )
    parser.add_argument(
        "--out",
        dest="trim_out",
        type=parse_time_value,
        default=None,
        metavar="TIME",
        help="analyse/export up to this time",
    )
    parser.add_argument(
        "--offset-ms",
        type=float,
        default=0.0,
        metavar="MS",
        help="nudge markers earlier (negative) or later (positive)",
    )
    parser.add_argument(
        "--stems",
        action="store_true",
        help="isolate the drum stem with demucs before beat tracking",
    )
    parser.add_argument(
        "--video-placeholders",
        action="store_true",
        help="OTIO only: add pre-sliced slug clips on V1 at marker cuts",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        metavar="FILE",
        help="output path (default <audio_stem>_beats.<format>)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="suppress the summary and timeline",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    console = Console()
    error_console = Console(stderr=True)

    audio = args.audio_file
    if not audio.is_file():
        parser.error(f"audio file not found: {audio}")
    if args.trim_out is not None and args.trim_out <= args.trim_in:
        parser.error("--out must be greater than --in")
    if not math.isfinite(args.offset_ms):
        parser.error("--offset-ms must be a finite number")
    if args.bpm is not None and (not math.isfinite(args.bpm) or args.bpm <= 0):
        parser.error("--bpm must be a positive number")

    try:
        rate = TimecodeRate.from_fps(args.fps)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        rate.timecode_to_frames(args.start_tc)
    except ValueError as exc:
        parser.error(f"invalid --start-tc: {exc}")

    output = args.output
    if output is None:
        output = default_output_path(audio, args.format)
    elif output.suffix == "":
        output = output.with_suffix(EXTENSIONS[args.format])

    try:
        analysis = analyse(
            audio,
            division=args.division,
            mode=args.mode,
            bpm_override=args.bpm,
            half_time=args.half_time,
            double_time=args.double_time,
            start=args.trim_in,
            end=args.trim_out,
            offset_ms=args.offset_ms,
            stems=args.stems,
        )
    except MissingStemsDependency as exc:
        error_console.print(f"[bold red]Stem isolation unavailable[/bold red]\n{exc}")
        return 2
    except Exception as exc:  # noqa: BLE001 - surface decoder/runtime failures
        error_console.print(
            f"[bold red]error:[/bold red] could not analyse {audio}: {exc}"
        )
        return 1

    markers = build_markers(analysis)

    try:
        written = export_timeline(
            args.format,
            output,
            analysis,
            markers,
            rate.fps,
            start_tc=args.start_tc,
            video_placeholders=args.video_placeholders,
        )
    except OSError as exc:
        error_console.print(
            f"[bold red]error:[/bold red] could not write {output}: {exc}"
        )
        return 1

    if not args.quiet:
        if not markers:
            console.print(
                "[yellow]No beats detected in the requested range; "
                "wrote an empty marker file.[/yellow]"
            )
        print_summary(
            console,
            analysis,
            markers,
            args.format,
            written,
            rate.fps,
            args.start_tc,
            video_placeholders=args.video_placeholders,
            width=max(40, min(100, console.size.width - 4)),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
