# nauts-replay-exporter

Export clips from **Awesomenauts** replays from the command line — no clicking through the replay
viewer. It uses the game's *own* replay renderer and video encoder, so the output looks exactly like the
in-game "Export replay to video file" feature, but it is scriptable, runs in the background and can do
hundreds of clips unattended (or several at once).

```text
python -m nautsexport find multikills --character ayla -o clips.json
python -m nautsexport export clips.json --workers 2 --no-topbar --no-music
```

* **Headless-ish & automatic** – a tiny proxy DLL inside the game loads replays by ID, selects the
  player to follow, fills in the export options and starts the encoder, all by calling the game's own
  functions. The game window can sit behind other windows; your mouse and keyboard are never touched.
* **Every export option** – camera (follow a player / automatic / red / blue / fixed position /
  whole-map overview), start time, duration, fps, resolution, encoder quality and all eight checkboxes.
* **Fixed-camera "stills"** – frame the entire map (or any area) at a kill moment and get a video + PNG.
* **Find the moments** – Python library that reads replay metadata and kill feeds: multikills, kills,
  deaths, first bloods, killing sprees, per-character stats …
* **Parallel exports** – run 2–3 game instances side by side.

> ⚠️ Works with the current Steam build of Awesomenauts (**build 423, "Version 5.0.1a"**) and replays it
> can play. It is an unofficial modification for personal use; it never touches online play.

## Documentation

| | |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | requirements, building the DLL, installing/uninstalling, ffmpeg |
| [docs/USAGE.md](docs/USAGE.md) | CLI reference, clip-list format, job-file format, Python API, examples |
| [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) | replay files, the in-game encoder, what the DLL does step by step |
| [docs/FFMPEG.md](docs/FFMPEG.md) | how the game uses ffmpeg, replacing it, x264 / NVENC / custom encoder flags |
| [docs/MODIFYING.md](docs/MODIFYING.md) | code tour, game addresses, adding features, porting to another game build |
| [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md) | how the replay viewer and encoder were reverse engineered |
| [docs/FEATURE_IDEAS.md](docs/FEATURE_IDEAS.md) | ideas for what to add next |

## Quick start

1. Install Python 3.10+, and (to build the DLL) Visual Studio 2022 with the C++ workload.
2. Build the DLL: `exporter\build.bat` (or download `xinput1_3.dll` from the releases page into `exporter\`).
3. `python -m nautsexport status` — checks the game folder (`--game-dir` / `NAUTS_GAME_DIR` if it isn't the default Steam path).
4. Optional but recommended: `python -m nautsexport ffmpeg install` (lets the game use a modern ffmpeg, enables x264).
5. Find and export:
   ```text
   python -m nautsexport find multikills --player YourName --character ayla -o clips.json
   python -m nautsexport export clips.json -o clips
   ```
   The game starts, exports every clip and quits. Videos are converted to H.264 MP4 (NVIDIA NVENC by
   default, `--convert x264` without an NVIDIA GPU).

To remove everything from the game folder: `python -m nautsexport uninstall` and `python -m nautsexport ffmpeg remove`.

## Repository layout

```text
exporter/       the in-game part: nauts_export.c -> xinput1_3.dll (proxy, 32-bit)
nautsexport/    Python package + CLI (replay parsing, kill-feed events, clip finders, job runner)
examples/       scripts: multikills, overview stills, deaths, first bloods, full matches, stats ...
re/             the reverse-engineering toolkit (Ghidra scripts, Frida scripts, small PE/minidump tools)
docs/           documentation
```
