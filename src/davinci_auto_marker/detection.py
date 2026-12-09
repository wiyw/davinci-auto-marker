"""Beat, energy, and musical-section analysis built on librosa."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

HOP_LENGTH = 512
FRAME_LENGTH = 2048
VALID_DIVISIONS: tuple[int, ...] = (1, 2, 4, 8)
VALID_MODES: tuple[str, ...] = ("fixed", "adaptive")
SECTION_LABELS: tuple[str, ...] = ("intro", "buildup", "drop", "breakdown")

STEMS_INSTALL_HINT = (
    "Stem isolation needs the optional 'demucs' extra. Install it with:\n"
    "  uv add 'davinci-auto-marker[stems]'\n"
    "or run:\n"
    '  uvx --from "davinci-auto-marker[stems] @ '
    'git+https://github.com/wiyw/davinci-auto-marker" '
    "davinci-auto-marker --stems ..."
)


class MissingStemsDependency(RuntimeError):
    """Raised when ``--stems`` is used without the optional demucs extra."""


@dataclass(frozen=True)
class BeatInfo:
    """One selected marker beat with its musical context."""

    index: int
    time: float
    energy: float
    flux: float
    contrast: float
    is_downbeat: bool
    section: str
    is_drop_entry: bool
    is_section_change: bool
    high_energy: bool

    @property
    def is_drop(self) -> bool:
        return self.section == "drop"

    @property
    def is_buildup(self) -> bool:
        return self.section == "buildup"

    @property
    def is_high_energy_downbeat(self) -> bool:
        return self.is_downbeat and self.high_energy


@dataclass(frozen=True)
class Analysis:
    """Result of analysing one audio file (or trimmed slice)."""

    audio_path: Path
    tempo: float
    effective_bpm: float
    sample_rate: int
    duration: float
    source_duration: float
    slice_start: float
    slice_end: float
    detected_beat_count: int
    grid_beat_count: int
    beats: tuple[BeatInfo, ...]
    section_counts: dict[str, int] = field(default_factory=dict)
    energy_curve: tuple[float, ...] = ()
    suggested_half_time: bool = False
    mode: str = "fixed"
    division: int = 2

    @property
    def marker_count(self) -> int:
        return len(self.beats)


def _scalar(value: object) -> float:
    """librosa has returned tempo as both a float and an array over releases."""
    return float(np.asarray(value).reshape(-1)[0])


def _normalise(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=float)
    if values.size == 0:
        return values
    low = float(np.percentile(values, 5))
    high = float(np.percentile(values, 95))
    if high - low < 1e-9:
        return np.full(values.shape, 0.5)
    return (np.clip(values, low, high) - low) / (high - low)


def _local_mean(
    envelope: np.ndarray, frames: np.ndarray, radius: int = 2
) -> np.ndarray:
    """Mean envelope value around each frame, clamped to the envelope bounds."""
    result = np.zeros(len(frames), dtype=float)
    if envelope.size == 0:
        return result
    for position, frame in enumerate(frames):
        centre = int(frame)
        start = max(0, centre - radius)
        stop = min(envelope.size, centre + radius + 1)
        if stop > start:
            result[position] = float(envelope[start:stop].mean())
    return result


def _moving_average(values: np.ndarray, window: int) -> np.ndarray:
    values = np.asarray(values, dtype=float)
    if values.size == 0 or window <= 1:
        return values.copy()
    window = min(window, values.size)
    left = (window - 1) // 2
    right = window - 1 - left
    padded = np.pad(values, (left, right), mode="edge")
    return np.convolve(padded, np.ones(window) / window, mode="valid")


def _resample_curve(values: np.ndarray, bins: int) -> np.ndarray:
    if values.size == 0:
        return np.zeros(bins)
    positions = np.linspace(0, values.size - 1, bins)
    return np.interp(positions, np.arange(values.size), values)


def _load_drum_stem(path: Path) -> tuple[np.ndarray, int]:
    try:
        from demucs.api import Separator
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise MissingStemsDependency(STEMS_INSTALL_HINT) from exc

    separator = Separator(model="htdemucs")
    _, separated = separator.separate_audio_file(str(path))
    drums = separated["drums"].detach().cpu().numpy()
    if drums.ndim > 1:
        drums = drums.mean(axis=0)
    return np.ascontiguousarray(drums, dtype=np.float32), int(separator.samplerate)


def _load_audio(
    path: Path,
    start: float,
    end: float | None,
    stems: bool,
) -> tuple[np.ndarray, int, float, float, float]:
    """Return samples, sample rate, source duration, slice start and slice end."""
    if stems:
        full_samples, sample_rate = _load_drum_stem(path)
        source_duration = float(len(full_samples) / sample_rate)
        lo = max(0, int(round(start * sample_rate)))
        hi = len(full_samples) if end is None else int(round(end * sample_rate))
        hi = max(lo, min(len(full_samples), hi))
        return (
            full_samples[lo:hi],
            sample_rate,
            source_duration,
            float(lo / sample_rate),
            float(hi / sample_rate),
        )

    try:
        info = sf.info(str(path))
        source_duration = float(info.frames / info.samplerate)
    except Exception:  # pragma: no cover - unusual containers
        source_duration = math.nan

    duration = None if end is None else max(0.0, end - start)
    samples, sample_rate = librosa.load(
        path, sr=None, mono=True, offset=start, duration=duration
    )
    if not math.isfinite(source_duration):
        source_duration = start + float(len(samples) / sample_rate)
    actual_end = end if end is not None else source_duration
    return samples, int(sample_rate), source_duration, float(start), float(actual_end)


def _target_bpm(
    detected_bpm: float,
    bpm_override: float | None,
    half_time: bool,
    double_time: bool,
) -> float:
    target = bpm_override if bpm_override is not None else detected_bpm
    if half_time:
        target /= 2.0
    if double_time:
        target *= 2.0
    return target


def _grid(
    detected_times: np.ndarray,
    duration: float,
    detected_bpm: float,
    bpm_override: float | None,
    half_time: bool,
    double_time: bool,
) -> tuple[np.ndarray, float]:
    """Apply tempo overrides and return the beat grid used for markers."""
    target = _target_bpm(detected_bpm, bpm_override, half_time, double_time)

    if bpm_override is not None:
        interval = 60.0 / target if target > 0 else 0.0
        if interval <= 0:
            return np.array([], dtype=float), target
        anchor = float(detected_times[0]) if detected_times.size else 0.0
        if anchor > duration:
            return np.array([], dtype=float), target
        count = int(math.floor((duration - anchor) / interval)) + 1
        times = anchor + np.arange(max(0, count), dtype=float) * interval
        return times[times <= duration + 1e-9], target

    if half_time and len(detected_times) > 0:
        return detected_times[::2], target

    if double_time and len(detected_times) > 0:
        if len(detected_times) > 1:
            midpoints = (detected_times[:-1] + detected_times[1:]) / 2.0
            return np.sort(np.concatenate([detected_times, midpoints])), target
        return detected_times, target

    return detected_times, target


def _classify_sections(energy: np.ndarray, flux: np.ndarray) -> list[str]:
    """Assign intro/buildup/drop/breakdown labels to each grid beat."""
    count = len(energy)
    if count == 0:
        return []

    smooth = _moving_average(energy, min(4, count))
    smooth_flux = _moving_average(flux, min(4, count))
    lag = max(1, min(4, count // 4 or 1))
    slope = smooth - np.concatenate([np.full(lag, smooth[0]), smooth[:-lag]])

    high = max(0.55, float(np.percentile(smooth, 65)))
    low = min(0.45, float(np.percentile(smooth, 35)))
    flux_high = float(np.percentile(smooth_flux, 55))
    intro_end = max(2, int(round(count * 0.08)))

    labels: list[str] = []
    for index in range(count):
        value = float(smooth[index])
        rising = float(slope[index])
        busy = float(smooth_flux[index])

        if value >= high and (busy >= flux_high or value >= high + 0.12):
            label = "drop"
        elif rising > 0.035 and value >= max(low, 0.18):
            label = "buildup"
        elif index < intro_end and value < high:
            label = "intro"
        else:
            # Quiet or steady non-drop material is treated as breakdown space.
            label = "breakdown"
        labels.append(label)
    return labels


def _adaptive_indices(
    sections: list[str],
    drop_entries: list[bool],
    section_changes: list[bool],
    division: int,
) -> list[int]:
    if not sections:
        return []

    drop_interval = max(1, min(division, 2))
    selected: list[int] = []
    last = -(10**9)
    for index, section in enumerate(sections):
        if section == "drop":
            interval = drop_interval
        elif section == "buildup":
            interval = 8
        else:
            interval = 16

        forced = index == 0 or drop_entries[index] or section_changes[index]
        if forced or index - last >= interval:
            selected.append(index)
            last = index
    return selected


def analyse(
    audio_path: str | Path,
    *,
    division: int = 2,
    mode: str = "fixed",
    bpm_override: float | None = None,
    half_time: bool = False,
    double_time: bool = False,
    start: float = 0.0,
    end: float | None = None,
    offset_ms: float = 0.0,
    stems: bool = False,
) -> Analysis:
    """Detect beats, classify sections, and choose marker beats."""
    if division not in VALID_DIVISIONS:
        raise ValueError(f"division must be one of {VALID_DIVISIONS}, got {division!r}")
    if mode not in VALID_MODES:
        raise ValueError(f"mode must be one of {VALID_MODES}, got {mode!r}")
    if half_time and double_time:
        raise ValueError("--half-time and --double-time are mutually exclusive")
    if not math.isfinite(start) or start < 0:
        raise ValueError("--in must be a finite, non-negative time")
    if end is not None and (not math.isfinite(end) or end <= start):
        raise ValueError("--out must be a finite time greater than --in")
    if not math.isfinite(offset_ms):
        raise ValueError("--offset-ms must be finite")

    path = Path(audio_path)
    samples, sample_rate, source_duration, slice_start, slice_end = _load_audio(
        path, start, end, stems
    )
    duration = float(len(samples) / sample_rate) if sample_rate else 0.0

    tempo, beat_frames = librosa.beat.beat_track(
        y=samples, sr=sample_rate, hop_length=HOP_LENGTH
    )
    detected_bpm = _scalar(tempo)
    detected_times = librosa.frames_to_time(
        beat_frames, sr=sample_rate, hop_length=HOP_LENGTH
    )

    stft = np.abs(librosa.stft(samples, n_fft=FRAME_LENGTH, hop_length=HOP_LENGTH))
    if stft.shape[1] > 1:
        flux = np.sqrt(np.sum(np.diff(stft, axis=1) ** 2, axis=0))
        flux = np.concatenate([[0.0], flux])
    else:
        flux = np.zeros(stft.shape[1])
    contrast = librosa.feature.spectral_contrast(S=stft, sr=sample_rate).mean(axis=0)
    onset = librosa.onset.onset_strength(
        y=samples, sr=sample_rate, hop_length=HOP_LENGTH
    )
    rms = librosa.feature.rms(
        y=samples, frame_length=FRAME_LENGTH, hop_length=HOP_LENGTH
    )[0]

    rms_norm = _normalise(rms)
    onset_norm = _normalise(onset)
    flux_norm = _normalise(flux)
    contrast_norm = _normalise(contrast)

    grid_times, effective_bpm = _grid(
        detected_times,
        duration,
        detected_bpm,
        bpm_override,
        half_time,
        double_time,
    )

    if grid_times.size == 0:
        return Analysis(
            audio_path=path,
            tempo=detected_bpm,
            effective_bpm=effective_bpm,
            sample_rate=sample_rate,
            duration=duration,
            source_duration=source_duration,
            slice_start=slice_start,
            slice_end=slice_end,
            detected_beat_count=int(len(detected_times)),
            grid_beat_count=0,
            beats=(),
            section_counts={},
            energy_curve=tuple(np.round(_resample_curve(rms_norm, 160), 4).tolist()),
            suggested_half_time=(
                detected_bpm > 145 and not half_time and bpm_override is None
            ),
            mode=mode,
            division=division,
        )

    grid_frames = librosa.time_to_frames(
        grid_times, sr=sample_rate, hop_length=HOP_LENGTH
    )
    rms_local = _normalise(_local_mean(rms_norm, grid_frames))
    onset_local = _normalise(_local_mean(onset_norm, grid_frames))
    flux_local = _normalise(_local_mean(flux_norm, grid_frames))
    contrast_local = _normalise(_local_mean(contrast_norm, grid_frames))

    energy = _normalise(
        0.45 * rms_local
        + 0.25 * onset_local
        + 0.20 * flux_local
        + 0.10 * contrast_local
    )

    sections = _classify_sections(energy, flux_local)
    drop_entries = [
        sections[i] == "drop" and (i == 0 or sections[i - 1] != "drop")
        for i in range(len(sections))
    ]
    section_changes = [
        i == 0 or sections[i] != sections[i - 1] for i in range(len(sections))
    ]

    if mode == "adaptive":
        selected = _adaptive_indices(sections, drop_entries, section_changes, division)
    else:
        selected = [index for index in range(len(grid_times)) if index % division == 0]

    high_threshold = max(0.55, float(np.percentile(energy, 70))) if energy.size else 1.0
    offset = offset_ms / 1000.0
    beats = tuple(
        BeatInfo(
            index=index,
            time=max(0.0, float(grid_times[index]) + offset),
            energy=float(energy[index]),
            flux=float(flux_local[index]),
            contrast=float(contrast_local[index]),
            is_downbeat=index % 4 == 0,
            section=sections[index],
            is_drop_entry=bool(drop_entries[index]),
            is_section_change=bool(section_changes[index]),
            high_energy=bool(energy[index] >= high_threshold),
        )
        for index in selected
    )

    counts = Counter(sections)
    return Analysis(
        audio_path=path,
        tempo=detected_bpm,
        effective_bpm=effective_bpm,
        sample_rate=sample_rate,
        duration=duration,
        source_duration=source_duration,
        slice_start=slice_start,
        slice_end=slice_end,
        detected_beat_count=int(len(detected_times)),
        grid_beat_count=int(len(grid_times)),
        beats=beats,
        section_counts={label: int(counts.get(label, 0)) for label in SECTION_LABELS},
        energy_curve=tuple(np.round(_resample_curve(rms_norm, 160), 4).tolist()),
        suggested_half_time=(
            detected_bpm > 145 and not half_time and bpm_override is None
        ),
        mode=mode,
        division=division,
    )
