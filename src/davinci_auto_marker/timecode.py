"""SMPTE timecode helpers for non-drop and drop-frame editing workflows."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction

SUPPORTED_FPS: tuple[float, ...] = (
    23.976,
    24.0,
    25.0,
    29.97,
    30.0,
    50.0,
    59.94,
    60.0,
)
DROP_FRAME_FPS: tuple[float, ...] = (29.97, 59.94)

_TIMECODE_RE = re.compile(r"^(\d{2,}):([0-5]\d):([0-5]\d)([:;])(\d{2})$")

# Exact frame durations for fractional rates, matching SMPTE 1000/1001 pulldown.
_FRAME_RATE_FRACTIONS: dict[float, Fraction] = {
    23.976: Fraction(24000, 1001),
    29.97: Fraction(30000, 1001),
    59.94: Fraction(60000, 1001),
}


def _canonical_fps(fps: float) -> float:
    for candidate in SUPPORTED_FPS:
        if abs(fps - candidate) <= 0.005:
            return candidate
    return fps


def normalize_fps(fps: float) -> float:
    """Return a supported canonical frame rate or raise ``ValueError``."""
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError(f"fps must be a positive number, got {fps!r}")
    canonical = _canonical_fps(fps)
    if canonical not in SUPPORTED_FPS:
        supported = ", ".join(f"{value:g}" for value in SUPPORTED_FPS)
        raise ValueError(f"unsupported fps {fps:g}; choose one of {supported}")
    return canonical


def nominal_fps(fps: float) -> int:
    """Integer frame count used to label a timecode second (24, 30, 60, ...)."""
    if fps <= 0:
        raise ValueError(f"fps must be positive, got {fps!r}")
    return int(math.floor(fps + 0.5))


def is_drop_frame(fps: float) -> bool:
    return _canonical_fps(fps) in DROP_FRAME_FPS


def drop_count(fps: float) -> int:
    """Frame numbers skipped per minute in drop-frame timecode."""
    if not is_drop_frame(fps):
        return 0
    # 2 for 29.97, 4 for 59.94.
    return max(1, int(math.floor(nominal_fps(fps) / 15 + 0.5)))


def frame_duration(fps: float) -> Fraction:
    """Exact duration of one frame at ``fps`` as a fraction of a second."""
    canonical = _canonical_fps(fps)
    if canonical in _FRAME_RATE_FRACTIONS:
        return 1 / _FRAME_RATE_FRACTIONS[canonical]
    return Fraction(1, nominal_fps(canonical))


@dataclass(frozen=True)
class TimecodeRate:
    """A timeline rate and whether its timecode drops frame numbers."""

    fps: float
    drop_frame: bool

    @classmethod
    def from_fps(cls, fps: float, drop_frame: bool | None = None) -> TimecodeRate:
        canonical = normalize_fps(fps)
        requested = is_drop_frame(canonical) if drop_frame is None else drop_frame
        if requested and not is_drop_frame(canonical):
            supported = ", ".join(f"{value:g}" for value in DROP_FRAME_FPS)
            raise ValueError(
                f"drop-frame is only supported at {supported} fps; "
                f"{canonical:g} fps is non-drop"
            )
        return cls(fps=canonical, drop_frame=requested)

    @property
    def nominal(self) -> int:
        return nominal_fps(self.fps)

    @property
    def separator(self) -> str:
        return ";" if self.drop_frame else ":"

    @property
    def standard(self) -> str:
        return "Drop-Frame" if self.drop_frame else "Non-Drop Frame"

    @property
    def label(self) -> str:
        return f"{self.fps:g} {self.standard} ({self.separator})"

    def frames_to_timecode(self, total_frames: int) -> str:
        return frames_to_timecode(total_frames, self.fps, self.drop_frame)

    def timecode_to_frames(self, timecode: str) -> int:
        return timecode_to_frames(timecode, self.fps, self.drop_frame)

    def add_frames(self, timecode: str, frames: int) -> str:
        return add_frames(timecode, frames, self.fps, self.drop_frame)

    def add_seconds(self, timecode: str, seconds: float) -> str:
        return add_seconds(timecode, seconds, self.fps, self.drop_frame)

    def seconds_to_timecode(self, seconds: float) -> str:
        return seconds_to_timecode(seconds, self.fps, self.drop_frame)


def seconds_to_frames(seconds: float, fps: float) -> int:
    """Convert audio seconds to an absolute frame number (round half up)."""
    if not math.isfinite(seconds):
        raise ValueError(f"seconds must be finite, got {seconds!r}")
    if seconds < 0:
        raise ValueError(f"seconds must be non-negative, got {seconds!r}")
    if fps <= 0:
        raise ValueError(f"fps must be positive, got {fps!r}")
    return int(math.floor(seconds * fps + 0.5))


def frames_to_timecode(
    total_frames: int, fps: float, drop_frame: bool | None = None
) -> str:
    """Format an absolute frame number as SMPTE timecode."""
    if total_frames < 0:
        raise ValueError(f"frame count must be non-negative, got {total_frames!r}")
    rate = TimecodeRate.from_fps(fps, drop_frame)
    nominal = rate.nominal
    separator = rate.separator

    if rate.drop_frame:
        drop = drop_count(rate.fps)
        frames_per_10_minutes = nominal * 600 - drop * 9
        frames_per_minute = nominal * 60 - drop
        tens, remainder = divmod(total_frames, frames_per_10_minutes)
        if remainder > drop:
            total_frames += drop * 9 * tens + drop * (
                (remainder - drop) // frames_per_minute
            )
        else:
            total_frames += drop * 9 * tens

    ff = total_frames % nominal
    total_seconds = total_frames // nominal
    ss = total_seconds % 60
    mm = (total_seconds // 60) % 60
    hh = total_seconds // 3600
    return f"{hh:02d}:{mm:02d}:{ss:02d}{separator}{ff:02d}"


def timecode_to_frames(
    timecode: str, fps: float, drop_frame: bool | None = None
) -> int:
    """Parse SMPTE timecode to an absolute frame number."""
    match = _TIMECODE_RE.match(timecode.strip())
    if match is None:
        raise ValueError(
            f"invalid timecode {timecode!r}; expected HH:MM:SS:FF or HH:MM:SS;FF"
        )
    hh, mm, ss, separator, ff = match.groups()
    hh_i, mm_i, ss_i, ff_i = int(hh), int(mm), int(ss), int(ff)

    detected_drop = separator == ";"
    rate = TimecodeRate.from_fps(
        fps, detected_drop if drop_frame is None else drop_frame
    )
    if detected_drop and not rate.drop_frame:
        raise ValueError(
            f"{timecode!r} uses drop-frame separators, but {rate.fps:g} fps is non-drop"
        )
    if ff_i >= rate.nominal:
        raise ValueError(
            f"frame {ff_i:02d} is out of range for {rate.fps:g} fps "
            f"(0-{rate.nominal - 1:02d})"
        )

    label_frames = (hh_i * 3600 + mm_i * 60 + ss_i) * rate.nominal + ff_i
    if not rate.drop_frame:
        return label_frames

    total_minutes = hh_i * 60 + mm_i
    drop = drop_count(rate.fps)
    if total_minutes % 10 != 0 and ss_i == 0 and ff_i < drop:
        raise ValueError(f"{timecode!r} names a frame that drop-frame timecode skips")
    skipped = drop * (total_minutes - total_minutes // 10)
    absolute = label_frames - skipped
    if absolute < 0:
        raise ValueError(f"{timecode!r} resolves before 00:00:00:00")
    return absolute


def add_frames(
    timecode: str, frames: int, fps: float, drop_frame: bool | None = None
) -> str:
    """Return ``timecode`` shifted by ``frames`` frames."""
    rate = TimecodeRate.from_fps(fps, drop_frame)
    total = rate.timecode_to_frames(timecode) + frames
    if total < 0:
        raise ValueError("resulting timecode would be before 00:00:00:00")
    return rate.frames_to_timecode(total)


def add_seconds(
    timecode: str, seconds: float, fps: float, drop_frame: bool | None = None
) -> str:
    """Return ``timecode`` shifted by ``seconds`` of audio."""
    return add_frames(timecode, seconds_to_frames(seconds, fps), fps, drop_frame)


def seconds_to_timecode(
    seconds: float, fps: float, drop_frame: bool | None = None
) -> str:
    """Convert audio seconds to SMPTE timecode starting at zero."""
    rate = TimecodeRate.from_fps(fps, drop_frame)
    return rate.frames_to_timecode(seconds_to_frames(seconds, rate.fps))


def timecode_standard(fps: float, drop_frame: bool | None = None) -> str:
    """Human-readable standard label used by the summary table."""
    return TimecodeRate.from_fps(fps, drop_frame).label
