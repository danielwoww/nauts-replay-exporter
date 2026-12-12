# Nauts Replay Exporter

Turn your **Awesomenauts** replays into clips for montages and highlight reels. Pick moments from a list and export hundreds of them unattended, with the game's own renderer and
encoder.

Tested on a real collection: **707 multikill clips** exported unattended from 2,222 replays (2019–2026,
game versions 3.2.8, 4.7.2 and 5.0.0 to 5.0.1a), at 1080p 60 fps.

> **Not a programmer?** Download **`Nauts Replay Exporter.exe`** from the
> [Releases page](https://github.com/danielwoww/nauts-replay-exporter/releases) and follow the
> **[step-by-step guide](docs/GUIDE.md)**. No Python or command line needed.
>
> ![The match scoreboard](docs/screenshots/scoreboard.png)
>
> Pick a match to see both teams, the recorded result, K/D, damage and healing. Double-click
> any player to inspect their kills, or filter by character and finishing ability across matches.
> [How to read replay files](analysis/closecall/README.md) · [Viewer research](docs/REVERSE_ENGINEERING.md#15-highlight-timeline-and-exact-finishers)

## Features

### Finding moments

* **From the replay data:** multikills, kills, deaths, first bloods, killing sprees, and close calls (kills
  that took just enough damage, kills at low HP and skillshot finishers). The
  [offline Python parser](analysis/closecall/README.md) reads sub-second kill times and finishing
  skill icons directly from the recordings. It also exposes HP, damage, movement and upgrade tracks.
  The packaged app includes a fast offline reader. For faster searches from source, run
  `exporter\build_index.bat` once and use 64-bit Python.

### Exporting

* **Old replays:** replays from game version 3.2.8 and newer play on the current game; your replay files
  aren't changed ([how](docs/OLD_REPLAYS.md)).
* **Every export option** of the game: camera, fps, resolution, encoder, and all eight HUD checkboxes
  (minimap, chat, top bar, kill messages, music …).
* **Cameras:** follow a player, the game's automatic director, a fixed position, the whole map, or `frame`:
  a still camera fitted around the fight automatically.
* **Slow motion and fast forward:** record at 0.125× to 8× playback speed.
* **Fast:** the game encodes straight to H.264 on an NVIDIA GPU, several game instances can export side by
  side, and an export server keeps them running between batches.
* **Runs in the background:** your mouse and keyboard are never used, the game window can be small,
  hidden or muted (the videos keep their sound), and Steam doesn't have to be running.
* **Desktop app** with an installer, or a command-line tool and Python library for scripting.

### Fixes for the game's replay bugs

* **Projectiles aimed down are drawn right:** the game's replays draw shots aimed downwards (Clunk's
  missiles, Raelyn's and Penny's shots, Derpl's turret mode, turret shots …) level, because the replay
  format can't store their angle. The exporter works the angle out from how each shot moves
  ([how](docs/HOW_IT_WORKS.md#projectile-angles)).
* **Matches you disconnected from:** when you disconnected or crashed and rejoined, the game saves the match
  as two replays and can only play the first part ("no further data for this replay"). The exporter merges
  the two parts into one playable replay, so the moments after the rejoin export too
  ([how](docs/USAGE.md#matches-recorded-as-two-replays)).
* **Clean sound:** the game's recorded sound crackles on loud moments, and some sounds of old replays play
  as noise; the exporter limits the one and silences the other ([how](docs/HOW_IT_WORKS.md#sound)).

![Clunk's missile aimed down: level in the game's replay (top), along its trail with the fix (bottom)](docs/screenshots/projectile_angles_clunk.jpg)

## Requirements

* Windows 10 or 11.
* Awesomenauts from Steam, current version (build 423, "Version 5.0.1a"). Replays of versions 3.2.8 (317),
  4.7.2 (412) and 5.0 (414–423) can be exported.
* About 2 GB of free RAM per game instance that exports.

## Quick start (command line)

The [app](docs/GUIDE.md) needs none of this. From a clone of this repository, with Python 3.10+:

```text
python -m nautsexport status                       # finds the game, shows what is installed
python -m nautsexport ffmpeg download              # gives the game a modern ffmpeg (MP4 output)
python -m nautsexport find multikills --character ayla -o clips.json
python -m nautsexport export clips.json -o clips --mute-game
```

`export` installs the exporter into the game folder, starts the game, exports every clip and quits. The
exporter DLL comes from the [releases](https://github.com/danielwoww/nauts-replay-exporter/releases)
(`xinput1_3.dll`, put it in `exporter\`) or is built with `exporter\build.bat`; see
[docs/INSTALL.md](docs/INSTALL.md).

## Documentation

| | |
|---|---|
| [GUIDE](docs/GUIDE.md) | the desktop app, step by step with screenshots: **start here** |
| [INSTALL](docs/INSTALL.md) | running from source, building the DLL and the app, installing and removing |
| [USAGE](docs/USAGE.md) | command-line reference, clip lists, job files, Python API |
| [HOW_IT_WORKS](docs/HOW_IT_WORKS.md) | replays, the in-game encoder, and what the exporter changes in the game |
| [FFMPEG](docs/FFMPEG.md) | how the game uses ffmpeg, encoders and custom encoder flags |
| [OLD_REPLAYS](docs/OLD_REPLAYS.md) | how 4.7.2 replays are made to play on the current game |
| [Close calls](analysis/closecall/README.md) | how close calls are read from the recorded replay data |
| [GUI internals](gui/README.md) | how the desktop app is put together, its tests |
| [MODIFYING](docs/MODIFYING.md) | code tour, game addresses, adding features, porting to another build |
| [REVERSE_ENGINEERING](docs/REVERSE_ENGINEERING.md) | how the replay viewer and encoder were reverse engineered ([toolkit](re/README.md)) |
| [FEATURE_IDEAS](docs/FEATURE_IDEAS.md) | ideas for what to add next |

## Repository layout

```text
exporter/     the in-game part: nauts_export.c -> xinput1_3.dll (32-bit proxy DLL)
nautsexport/  Python package and command-line tool: replay parsing, moment finders, job runner
gui/          desktop app (tkinter)
installer/    builds the one-file app (PyInstaller)
analysis/     close-call analysis of the recorded replay data
examples/     example scripts
re/           reverse-engineering toolkit (Ghidra, Frida and small PE tools)
docs/         documentation
```

## Disclaimer

This is an unofficial fan project. It is not affiliated with or endorsed by Ronimo Games, the makers of
Awesomenauts, or Atari. It contains no game files: it works with your own installed copy of the game.

The exporter changes the game only in memory and only when it is started for an export; normal play,
including online play, is untouched. Your replays and save game are never modified: to repair a match
that was saved as two replays, the exporter writes a merged copy next to them and keeps both originals.
Use it at your own risk.

## License

MIT, see [LICENSE](LICENSE). The licence covers this project's own code and docs only; Awesomenauts and its
assets belong to Atari.
