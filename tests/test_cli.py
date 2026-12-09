from __future__ import annotations

from argparse import ArgumentTypeError
from pathlib import Path
from xml.etree import ElementTree as ET

import opentimelineio as otio
import pytest

from davinci_auto_marker import __version__
from davinci_auto_marker.cli import main, parse_time_value
from davinci_auto_marker.detection import MissingStemsDependency


def test_parse_time_value_accepts_seconds_and_clock() -> None:
    assert parse_time_value("12.5") == pytest.approx(12.5)
    assert parse_time_value("1:23") == pytest.approx(83.0)
    assert parse_time_value("1:02:03.5") == pytest.approx(3723.5)
    with pytest.raises(ArgumentTypeError):
        parse_time_value("1:70")
    with pytest.raises(ArgumentTypeError):
        parse_time_value("nope")


def test_cli_edl_summary_table(click_track, tmp_path: Path, capsys) -> None:
    audio = click_track(seconds=6.0)
    output = tmp_path / "track.edl"

    result = main(
        [
            str(audio),
            "--fps",
            "24",
            "--mode",
            "fixed",
            "--division",
            "1",
            "-o",
            str(output),
        ]
    )

    assert result == 0
    printed = capsys.readouterr().out
    for token in (
        "Detected BPM",
        "Effective BPM",
        "Timecode",
        "Markers",
        "Sections",
        "Energy timeline",
        "Output",
    ):
        assert token in printed

    text = output.read_text(encoding="utf-8")
    assert "FCM: NON-DROP FRAME" in text
    assert text.count("* |C:") >= 8


def test_cli_drop_frame_edl(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=4.0)
    output = tmp_path / "drop.edl"

    assert main([str(audio), "--fps", "29.97", "-o", str(output)]) == 0

    text = output.read_text(encoding="utf-8")
    assert "FCM: DROP FRAME" in text
    assert ";" in text


def test_cli_otio_export(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=6.0)
    output = tmp_path / "markers.otio"

    assert main([str(audio), "--format", "otio", "-o", str(output)]) == 0

    timeline = otio.adapters.read_from_file(str(output))
    assert timeline.name == "click Beats"
    audio_track = timeline.tracks[-1]
    assert len(audio_track[0].markers) > 0


def test_cli_otio_video_placeholders(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=6.0)
    output = tmp_path / "placeholders.otio"

    assert (
        main(
            [
                str(audio),
                "--format",
                "otio",
                "--video-placeholders",
                "-o",
                str(output),
            ]
        )
        == 0
    )

    timeline = otio.adapters.read_from_file(str(output))
    assert [track.name for track in timeline.tracks] == ["V1", "A1"]


def test_cli_fcpxml_export(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=4.0)
    output = tmp_path / "markers.fcpxml"

    assert (
        main([str(audio), "--format", "fcpxml", "--fps", "25", "-o", str(output)]) == 0
    )

    root = ET.parse(output).getroot()
    assert root.attrib["version"] == "1.9"
    assert len(root.findall(".//marker")) > 0
    sequence = root.find(".//sequence")
    assert sequence is not None
    assert sequence.attrib["tcFormat"] == "NDF"


@pytest.mark.parametrize(
    ("fmt", "suffix"),
    [("edl", ".edl"), ("otio", ".otio"), ("fcpxml", ".fcpxml")],
)
def test_cli_default_output_path(
    click_track, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fmt: str, suffix: str
) -> None:
    monkeypatch.chdir(tmp_path)
    audio = click_track(seconds=3.0, name="song.wav")

    assert main([str(audio), "--format", fmt, "--quiet"]) == 0
    assert (tmp_path / f"song_beats{suffix}").exists()


def test_cli_output_without_suffix_gets_extension(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=3.0)
    target = tmp_path / "custom"

    assert main([str(audio), "--quiet", "-o", str(target)]) == 0
    assert (tmp_path / "custom.edl").exists()


def test_cli_trim_and_offset(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=8.0)
    output = tmp_path / "trim.edl"

    assert (
        main(
            [
                str(audio),
                "--in",
                "0:02",
                "--out",
                "0:06",
                "--offset-ms",
                "-15",
                "-o",
                str(output),
            ]
        )
        == 0
    )
    assert output.exists()


def test_cli_adaptive_mode(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=8.0, bpm=128.0)
    output = tmp_path / "adaptive.edl"

    assert main([str(audio), "--mode", "adaptive", "-o", str(output)]) == 0
    assert output.exists()


def test_cli_quiet_suppresses_summary(click_track, tmp_path: Path, capsys) -> None:
    audio = click_track(seconds=3.0)
    output = tmp_path / "quiet.edl"

    assert main([str(audio), "--quiet", "-o", str(output)]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_cli_version(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_cli_rejects_invalid_arguments(click_track, tmp_path: Path) -> None:
    audio = click_track(seconds=2.0)

    with pytest.raises(SystemExit) as bad_timecode:
        main([str(audio), "--start-tc", "not-a-timecode"])
    assert bad_timecode.value.code == 2

    with pytest.raises(SystemExit) as bad_division:
        main([str(audio), "--division", "3"])
    assert bad_division.value.code == 2

    with pytest.raises(SystemExit) as bad_trim:
        main([str(audio), "--in", "4", "--out", "2"])
    assert bad_trim.value.code == 2

    with pytest.raises(SystemExit) as both_tempo:
        main([str(audio), "--half-time", "--double-time"])
    assert both_tempo.value.code == 2

    with pytest.raises(SystemExit) as bad_fps:
        main([str(audio), "--fps", "27"])
    assert bad_fps.value.code == 2

    with pytest.raises(SystemExit) as bad_bpm:
        main([str(audio), "--bpm", "0"])
    assert bad_bpm.value.code == 2

    with pytest.raises(SystemExit) as missing_file:
        main([str(tmp_path / "missing.wav")])
    assert missing_file.value.code == 2


def test_cli_stems_fallback_hint(
    click_track, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    audio = click_track(seconds=2.0)

    def fail(*args, **kwargs):
        raise MissingStemsDependency(
            "demucs is missing; install davinci-auto-marker[stems]"
        )

    monkeypatch.setattr("davinci_auto_marker.cli.analyse", fail)
    result = main([str(audio), "--stems", "-o", str(tmp_path / "x.edl")])

    assert result == 2
    assert "demucs" in capsys.readouterr().err
