# Installing

> **Just want to use it?** Download `Nauts Replay Exporter.exe` from the releases page and follow
> [GUIDE.md](GUIDE.md): the app installs itself, finds the game, installs the exporter and fetches ffmpeg
> with a few clicks. The rest of this page is the developer install (Python, building the DLL).

## Requirements

* Windows, Awesomenauts from Steam (build 423 — the current "Version 5.0.1a"). Steam doesn't have to be
  running: without it the DLL closes the game's "Connecting to Steam" popup the way its "Play offline"
  button does, so the popup isn't recorded (set `NAUTS_REQUIRE_STEAM=1` to refuse to export without Steam).
* Python 3.10 or newer (only the standard library is needed).
* To build the DLL yourself: Visual Studio 2022 (Community is fine) with **Desktop development with C++**
  (the x86 toolchain is included). Or use a prebuilt `xinput1_3.dll` from the GitHub releases.
* For MP4 conversion: `ffmpeg` on PATH (any recent "full" build, e.g. `winget install Gyan.FFmpeg`).
  NVENC conversion needs an NVIDIA GPU; use `--convert x264` otherwise.
* RAM: one game instance uses about 1.8 GB. Plan ~2 GB per parallel worker.

## 1. Build the exporter DLL

```text
exporter\build.bat
```

This compiles `exporter\nauts_export.c` with the 32-bit MSVC compiler into `exporter\xinput1_3.dll`
(the game is a 32-bit program). `build.bat` assumes Visual Studio 2022 Community in the default location;
edit the `vcvarsall.bat` path in it for other editions.

## 2. Point the tool at the game

The game folder is found automatically in the default Steam folder and in every other Steam library folder
(`steamapps\libraryfolders.vdf`). Otherwise pass
`--game-dir "D:\Games\Awesomenauts"` to every command or set the environment variable `NAUTS_GAME_DIR`.

```text
python -m nautsexport status
```

## 3. Install the DLL into the game

`export` installs it automatically; to do it by hand:

```text
python -m nautsexport install
```

What this does: the game's own `xinput1_3.dll` (the Xbox controller library it ships with) is renamed to
`xinput1_3_orig.dll`, and the exporter is copied in as `xinput1_3.dll`. The exporter forwards every
XInput function to the original, so controllers keep working. **Unless the game is started with
`-nautsjob <file>` the exporter does nothing at all** — normal play (including online) is untouched.

Uninstall: `python -m nautsexport uninstall` (or: delete `xinput1_3.dll`, rename `xinput1_3_orig.dll`
back; or let Steam "Verify integrity of game files").

## 4. ffmpeg for the in-game encoder (recommended)

The game ships a 2015 ffmpeg that can only write MPEG-1. Give it a modern one:

```text
python -m nautsexport ffmpeg install            # uses the ffmpeg on PATH, or --ffmpeg C:\path\ffmpeg.exe
python -m nautsexport ffmpeg download           # or download the gyan.dev essentials build (~100 MB)
```

This enables the x264 encoder options and the "custom" encoder. Details in [FFMPEG.md](FFMPEG.md).

## Notes and safety

* Export runs disable the game's save-game writing (so parallel instances can't corrupt your profile).
* Export runs bypass the game's "already running" check so several instances can run; don't play the
  game while a big export is running if your PC is short on RAM.
* The tool only reads `Data\Replays`; your replays are never modified.
* Output from the game lands in `Data\ReplayEncoder` first and is moved/converted to your output folder.
