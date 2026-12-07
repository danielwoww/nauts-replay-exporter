# nauts-replay-exporter

Export clips from **Awesomenauts** replays from the command line — no clicking through the replay
viewer. It uses the game's *own* replay renderer and video encoder, so the output looks exactly like the
in-game "Export replay to video file" feature, but it is scriptable, runs in the background and can do
hundreds of clips unattended (or several at once).

> **Not a programmer?** Download **`Nauts Replay Exporter.exe`** from the
> [Releases page](https://github.com/danielwoww/nauts-replay-exporter/releases), double-click it and follow
> the **[step-by-step guide with screenshots](docs/GUIDE.md)**. No Python or command line needed.

```text
python -m nautsexport find multikills --character ayla -o clips.json
python -m nautsexport export clips.json --workers 2 --no-topbar --no-music
```

* **Headless-ish & automatic** – a tiny proxy DLL inside the game loads replays by ID, selects the
  player to follow, fills in the export options and starts the encoder, all by calling the game's own
  functions. The game window can sit behind other windows; your mouse and keyboard are never touched.
* **Every export option** – camera (follow a player / automatic / red / blue / fixed position /
  whole-map overview), start time, duration, fps, resolution, encoder quality and all eight checkboxes.
* **Fixed-camera "stills"** – frame the entire map (or any area) at a kill moment and get a video + PNG, or let
  `--camera frame` measure where the players are and fit a still camera around the fight automatically.
* **Find the moments** – Python library that reads replay metadata and kill feeds: multikills, kills,
  deaths, first bloods, killing sprees, per-character stats … and a **close-call analysis** that reads the
  recorded health/damage data in replays: just-enough kills, low-HP kills, skillshot kills (exact times).
* **Old replays too** – 4.7.2 (version 412) replays play on the current game, no conversion needed.
* **Fast** – the game encodes straight to H.264 on the GPU (NVENC), runs 2–3 instances side by side, and
  an export server keeps instances running so there is no start-up per batch.
* **Slow motion / fast forward** – record at 0.125×–8× playback speed.
* **Quiet and Steam-optional** – mute the game while it exports (the videos keep their sound); no Steam,
  or Steam that can't reach its servers, is handled by the game's own offline mode.
* **Desktop app** – a GUI with real character names, a setup window and a one-file installer.

> ⚠️ Works with the current Steam build of Awesomenauts (**build 423, "Version 5.0.1a"**), and exports
> replays of versions 412 (4.7.2) and 414–423 — see [docs/OLD_REPLAYS.md](docs/OLD_REPLAYS.md). Steam doesn't
> have to be running (offline mode). It is an unofficial modification for personal use; it never touches online play.

## Documentation

| | |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | **start here if you're not a programmer**: install the app, set it up, export (with screenshots) |
| [docs/INSTALL.md](docs/INSTALL.md) | requirements, building the DLL, installing/uninstalling, ffmpeg |
| [docs/USAGE.md](docs/USAGE.md) | CLI reference, clip-list format, job-file format, Python API, examples |
| [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) | replay files, the in-game encoder, what the DLL does step by step |
| [docs/FFMPEG.md](docs/FFMPEG.md) | how the game uses ffmpeg, replacing it, x264 / NVENC / custom encoder flags |
| [docs/MODIFYING.md](docs/MODIFYING.md) | code tour, game addresses, adding features, porting to another game build |
| [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md) | how the replay viewer and encoder were reverse engineered |
| [docs/OLD_REPLAYS.md](docs/OLD_REPLAYS.md) | how 4.7.2 (version 412) replays are made to play on the current game |
| [docs/FEATURE_IDEAS.md](docs/FEATURE_IDEAS.md) | ideas for what to add next |

## Quick start

1. Install Python 3.10+, and (to build the DLL) Visual Studio 2022 with the C++ workload.
2. Build the DLL: `exporter\build.bat` (or download `xinput1_3.dll` from the releases page into `exporter\`).
3. `python -m nautsexport status` — checks the game folder (`--game-dir` / `NAUTS_GAME_DIR` if it isn't the default Steam path).
4. `python -m nautsexport ffmpeg install` — gives the game a modern ffmpeg (needed for the default NVENC/x264 output).
5. Find and export:
   ```text
   python -m nautsexport find multikills --player YourName --character ayla -o clips.json
   python -m nautsexport export clips.json -o clips
   ```
   The game starts, exports every clip and quits. With the default `--quality nvenc` the game writes H.264
   MP4 directly on an NVIDIA GPU (no NVIDIA GPU: `--quality x264-high` or `--quality mpeg-high`).
6. Many batches? `python -m nautsexport server start --count 2`, then `export ... --server`.
7. Prefer a window? `python gui\nauts_gui.py` (or the packaged app, see [docs/GUIDE.md](docs/GUIDE.md)) — search
   replays and moments (multikills, kills, deaths, first bloods, sprees, close calls), set every export option
   and mass-export (see [gui/README.md](gui/README.md)).
8. Build the one-file app yourself: `python -m pip install pyinstaller`, then `python installer\build_app.py`
   → `dist\Nauts Replay Exporter.exe`.
8. Run the game windowed or hidden while it exports: `--window 960x540 --hidden`.

To remove everything from the game folder: `python -m nautsexport uninstall` and `python -m nautsexport ffmpeg remove`.

## Repository layout

```text
exporter/       the in-game part: nauts_export.c -> xinput1_3.dll (proxy, 32-bit)
nautsexport/    Python package + CLI (replay parsing, kill-feed events, clip finders, job runner)
examples/       scripts: multikills, overview stills, deaths, first bloods, full matches, stats ...
analysis/       close-call analysis from recorded replay data (health tracks, damage numbers, animations)
gui/            desktop app (tkinter): search replays and moments, all export settings, mass export
re/             the reverse-engineering toolkit (Ghidra scripts, Frida scripts, small PE/minidump tools)
docs/           documentation
```
