from __future__ import annotations

import pytest

from davinci_auto_marker.timecode import (
    DROP_FRAME_FPS,
    SUPPORTED_FPS,
    TimecodeRate,
    add_frames,
    add_seconds,
    drop_count,
    frames_to_timecode,
    is_drop_frame,
    nominal_fps,
    normalize_fps,
    seconds_to_frames,
    seconds_to_timecode,
    timecode_to_frames,
)


@pytest.mark.parametrize(
    ("fps", "expected"),
    [
        (23.976, 24),
        (24.0, 24),
        (25.0, 25),
        (29.97, 30),
        (30.0, 30),
        (50.0, 50),
        (59.94, 60),
        (60.0, 60),
    ],
)
def test_nominal_fps(fps: float, expected: int) -> None:
    assert nominal_fps(fps) == expected


@pytest.mark.parametrize(
    ("fps", "drop", "drop_frames"),
    [
        (23.976, False, 0),
        (24.0, False, 0),
        (25.0, False, 0),
        (29.97, True, 2),
        (30.0, False, 0),
        (50.0, False, 0),
        (59.94, True, 4),
        (60.0, False, 0),
    ],
)
def test_drop_frame_detection(fps: float, drop: bool, drop_frames: int) -> None:
    assert is_drop_frame(fps) is drop
    assert drop_count(fps) == drop_frames


def test_normalize_fps_snaps_and_rejects() -> None:
    assert normalize_fps(23.98) == 23.976
    assert normalize_fps(29.97) == 29.97
    with pytest.raises(ValueError):
        normalize_fps(12.0)
    with pytest.raises(ValueError):
        normalize_fps(-30.0)


@pytest.mark.parametrize(
    ("fps", "seconds", "expected"),
    [
        (23.976, 0.0, "00:00:00:00"),
        (23.976, 1.0, "00:00:01:00"),
        (24.0, 1.5, "00:00:01:12"),
        (25.0, 2.04, "00:00:02:01"),
        (29.97, 1.0, "00:00:01;00"),
        (29.97, 60.0, "00:00:59;28"),
        (30.0, 0.5, "00:00:00:15"),
        (50.0, 0.02, "00:00:00:01"),
        (59.94, 1.0, "00:00:01;00"),
        (60.0, 1.5, "00:00:01:30"),
    ],
)
def test_seconds_to_timecode_across_rates(
    fps: float, seconds: float, expected: str
) -> None:
    assert seconds_to_timecode(seconds, fps) == expected


@pytest.mark.parametrize(
    ("frames", "fps", "expected"),
    [
        (0, 29.97, "00:00:00;00"),
        (1799, 29.97, "00:00:59;29"),
        (1800, 29.97, "00:01:00;02"),
        (17982, 29.97, "00:10:00;00"),
        (107892, 29.97, "01:00:00;00"),
        (1800, 59.94, "00:00:30;00"),
        (215784, 59.94, "01:00:00;00"),
        (1800, 30.0, "00:01:00:00"),
        (1800, 24.0, "00:01:15:00"),
        (1800, 25.0, "00:01:12:00"),
        (1800, 60.0, "00:00:30:00"),
    ],
)
def test_frames_to_timecode_exact(frames: int, fps: float, expected: str) -> None:
    assert frames_to_timecode(frames, fps) == expected


@pytest.mark.parametrize(
    ("timecode", "fps", "frames"),
    [
        ("00:00:59;29", 29.97, 1799),
        ("00:01:00;02", 29.97, 1800),
        ("00:10:00;00", 29.97, 17982),
        ("01:00:00;00", 29.97, 107892),
        ("01:00:00;00", 59.94, 215784),
        ("00:01:15:00", 24.0, 1800),
    ],
)
def test_timecode_to_frames_exact(timecode: str, fps: float, frames: int) -> None:
    assert timecode_to_frames(timecode, fps) == frames


@pytest.mark.parametrize("timecode", ["00:01:00;00", "00:01:00;01"])
def test_drop_frame_skipped_labels_rejected(timecode: str) -> None:
    with pytest.raises(ValueError):
        timecode_to_frames(timecode, 29.97)


def test_drop_frame_validator_guards_non_drop_rates() -> None:
    for fps in (23.976, 24.0, 25.0, 30.0, 50.0, 60.0):
        with pytest.raises(ValueError):
            TimecodeRate.from_fps(fps, drop_frame=True)


def test_23976_is_non_drop_frame() -> None:
    rate = TimecodeRate.from_fps(23.976)
    assert rate.drop_frame is False
    assert rate.separator == ":"
    assert rate.frames_to_timecode(24) == "00:00:01:00"
    with pytest.raises(ValueError):
        rate.timecode_to_frames("00:00:01;00")


@pytest.mark.parametrize("fps", DROP_FRAME_FPS)
def test_drop_frame_round_trip(fps: float) -> None:
    for frames in (0, 1, 1798, 1800, 17982, 36000, 107892):
        timecode = frames_to_timecode(frames, fps)
        assert timecode_to_frames(timecode, fps) == frames


@pytest.mark.parametrize("fps", SUPPORTED_FPS)
def test_non_drop_round_trip(fps: float) -> None:
    rate = TimecodeRate.from_fps(fps, drop_frame=False)
    for frames in (0, 1, 1798, 1800, 108000):
        timecode = rate.frames_to_timecode(frames)
        assert rate.timecode_to_frames(timecode) == frames


@pytest.mark.parametrize(
    ("start", "seconds", "fps", "expected"),
    [
        ("01:00:00:00", 0.5, 30.0, "01:00:00:15"),
        ("01:00:00:00", 1.5, 24.0, "01:00:01:12"),
        ("01:00:00:00", 1.0, 29.97, "01:00:01;00"),
        ("01:00:00:00", 60.0, 29.97, "01:00:59;28"),
        ("01:00:00:29", 1 / 30, 30.0, "01:00:01:00"),
        ("01:00:59;29", 1 / 29.97, 29.97, "01:01:00;02"),
    ],
)
def test_add_seconds(start: str, seconds: float, fps: float, expected: str) -> None:
    assert add_seconds(start, seconds, fps) == expected


def test_add_frames_crosses_drop_boundary() -> None:
    assert add_frames("01:00:59;29", 1, 29.97) == "01:01:00;02"
    assert add_frames("01:00:59:29", 1, 30.0) == "01:01:00:00"


def test_seconds_to_frames_rounds_half_up() -> None:
    assert seconds_to_frames(1 / 60, 30.0) == 1
    assert seconds_to_frames(0.49 / 30, 30.0) == 0
    assert seconds_to_frames(0.51 / 30, 30.0) == 1


@pytest.mark.parametrize(
    ("timecode", "fps"),
    [
        ("00:00:00:25", 25.0),
        ("00:00:00:60", 60.0),
        ("00:00:00:24", 23.976),
    ],
)
def test_timecode_frame_out_of_range(timecode: str, fps: float) -> None:
    with pytest.raises(ValueError):
        timecode_to_frames(timecode, fps)


@pytest.mark.parametrize(
    "timecode",
    ["", "1:00:00:00", "00:60:00:00", "00:00:60:00", "00:00:00", "aa:bb:cc:dd"],
)
def test_invalid_timecode_format(timecode: str) -> None:
    with pytest.raises(ValueError):
        timecode_to_frames(timecode, 30.0)


def test_negative_and_non_finite_values_rejected() -> None:
    with pytest.raises(ValueError):
        seconds_to_frames(-1.0, 30.0)
    with pytest.raises(ValueError):
        seconds_to_frames(float("nan"), 30.0)
    with pytest.raises(ValueError):
        frames_to_timecode(-1, 30.0)
    with pytest.raises(ValueError):
        nominal_fps(0.0)
    with pytest.raises(ValueError):
        nominal_fps(-30.0)
