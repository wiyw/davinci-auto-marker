# davinci-auto-marker

[![CI](https://github.com/wiyw/davinci-auto-marker/actions/workflows/ci.yml/badge.svg)](https://github.com/wiyw/davinci-auto-marker/actions/workflows/ci.yml)

`davinci-auto-marker` turns an audio file into frame-accurate timeline markers
for **DaVinci Resolve**, **Final Cut Pro**, and **Premiere Pro**. It detects
beats, estimates musical sections, finds drops and build-ups, and exports
markers that stay locked to the music when you slide or trim the audio clip.
The installed command is `davinci-auto-marker` (Python package:
`davinci_auto_marker`).

- Detects tempo, beats, local energy, spectral flux, and spectral contrast with
  [librosa](https://librosa.org/).
- Classifies song sections as `intro`, `buildup`, `drop`, and `breakdown`.
- Exports CMX 3600 EDL, OpenTimelineIO (`.otio`), or FCPXML 1.9+.
- Handles non-drop and true drop-frame SMPTE timecode.
- Offers fixed and adaptive cut density, tempo overrides, trims, and transient
  nudging.
- Optionally isolates drums with Demucs before beat tracking.

## Quickstart with uvx

Until `davinci-auto-marker` is published on PyPI, run it directly from GitHub:

```bash
uvx --from git+https://github.com/wiyw/davinci-auto-marker davinci-auto-marker song.wav
uvx --from git+https://github.com/wiyw/davinci-auto-marker davinci-auto-marker song.wav --fps 29.97 --mode adaptive
uvx --from git+https://github.com/wiyw/davinci-auto-marker davinci-auto-marker song.wav --format otio --video-placeholders
uvx --from git+https://github.com/wiyw/davinci-auto-marker davinci-auto-marker song.wav --format fcpxml --fps 25
```

Install it as a tool if you use it often:

```bash
uv tool install git+https://github.com/wiyw/davinci-auto-marker
davinci-auto-marker song.wav
```

Optional drum isolation needs the `stems` extra:

```bash
uvx --from "davinci-auto-marker[stems] @ git+https://github.com/wiyw/davinci-auto-marker" davinci-auto-marker song.wav --stems
```

From a checkout:

```bash
git clone https://github.com/wiyw/davinci-auto-marker.git
cd davinci-auto-marker
uv sync
uv run davinci-auto-marker song.wav
```

## DaVinci Resolve import

Set the Resolve project frame rate and start timecode to match the export
(`--fps`, default `30`; `--start-tc`, default `01:00:00:00`).

### EDL markers

1. In Resolve, open the target timeline.
2. Choose **File > Import > Timeline Markers from EDL**.
3. Select the generated `.edl` file.

Resolve Free 21+ supports this import path. You can also use
**File > Import > Timeline** to bring in the EDL as a timeline.

### OTIO and FCPXML

- Resolve: **File > Import > Timeline**, then choose the `.otio` or `.fcpxml`
  file. OTIO markers are attached to the audio clip, so they move with the clip.
- Final Cut Pro: **File > Import > XML**, then choose the `.fcpxml` file.
- Premiere Pro: **File > Import**, then choose the `.fcpxml` file.

The OTIO exporter also accepts `--video-placeholders` to add pre-sliced slug
clips on V1 at each marker cut, which is useful as a rough assembly guide.

## Marker colors

| Color | Meaning |
| --- | --- |
| `ResolveColorRed` | Drop or chorus section |
| `ResolveColorYellow` | Downbeat, build-up, or section transition |
| `ResolveColorBlue` | Standard beat |

## Timecode

- `29.97` and `59.94` use true drop-frame timecode with `;` separators and the
  correct skipped frame numbers.
- All other supported rates use non-drop-frame timecode with `:` separators.
  This includes the integer rates (`24`, `25`, `30`, `50`, `60`) and `23.976`
  (24000/1001), which is always NDF in SMPTE and Resolve workflows.
- Drop-frame is applied automatically from `--fps`; the EDL header records
  `FCM: DROP FRAME` or `FCM: NON-DROP FRAME`.

## Musical structure

Sections are classified from smoothed RMS energy, onset strength, spectral flux,
and spectral contrast:

- `intro`: opening low-energy material.
- `buildup`: rising energy leading into a drop.
- `drop`: sustained high-energy chorus or drop.
- `breakdown`: quiet or steady non-drop space.

Drop-entry beats are tagged separately and become red markers.

## Cut density

`--mode fixed` respects `--division`:

- `1`: every beat
- `2`: every second beat (half-time feel)
- `4`: every bar / downbeat
- `8`: every two bars

`--mode adaptive` changes spacing by section:

- drops: every 1-2 beats
- build-ups: every 2 bars
- intro/breakdown: every 4 bars
- section changes and drop entries are always kept

## Tempo and sync controls

- `--bpm 128` builds a fixed beat grid at the requested tempo.
- `--half-time` and `--double-time` override the marker pulse. If the detected
  tempo is above 145 BPM, the CLI suggests `--half-time` automatically.
- `--in` and `--out` restrict analysis and export to the edit slice. Times accept
  seconds, `MM:SS`, or `HH:MM:SS`.
- `--offset-ms -15` nudges markers earlier so cuts feel locked to transients.
  Positive values move them later.

## Flag reference

| Flag | Default | Description |
| --- | --- | --- |
| `AUDIO_FILE` | required | Audio file to analyse |
| `--format {edl,otio,fcpxml}` | `edl` | Export format |
| `--fps RATE` | `30.0` | Timeline frame rate: `23.976`, `24`, `25`, `29.97`, `30`, `50`, `59.94`, `60` |
| `--start-tc TIMECODE` | `01:00:00:00` | Timeline start timecode; drop-frame uses `;` |
| `--division {1,2,4,8}` | `2` | Fixed-mode subdivision |
| `--mode {fixed,adaptive}` | `fixed` | Cut density mode |
| `--bpm BPM` | detected | Override tempo with a fixed beat grid |
| `--half-time` | off | Halve marker tempo |
| `--double-time` | off | Double marker tempo by adding midpoint beats |
| `--in TIME` | `0` | Start of the analysed/exported slice |
| `--out TIME` | end | End of the analysed/exported slice |
| `--offset-ms MS` | `0.0` | Shift markers earlier or later |
| `--stems` | off | Isolate drums with Demucs before tracking |
| `--video-placeholders` | off | OTIO only: add slug clips on V1 at cuts |
| `-o`, `--output FILE` | `<stem>_beats.<format>` | Output path |
| `--quiet` | off | Suppress the summary and timeline |
| `--version` | | Print version |

## Development

```bash
uv sync --dev
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```

The test suite uses only procedurally generated audio. It builds click tracks
and dynamic-energy sine/noise bursts in temporary directories, then checks frame
math, beat accuracy within one frame, section labels, and the structure of every
export format.

Continuous integration runs pytest and Ruff on every push and pull request via
`.github/workflows/ci.yml`.

## Repository

Source and issue tracker:
https://github.com/wiyw/davinci-auto-marker

## License

MIT
