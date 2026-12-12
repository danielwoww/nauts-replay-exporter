# Installing from source

> **Just want to use it?** Download `Nauts Replay Exporter.exe` from the
> [Releases page](https://github.com/danielwoww/nauts-replay-exporter/releases) and follow
> [GUIDE.md](GUIDE.md). This page is for running the command-line tool, the library or the GUI from a
> clone of the repository.

## Requirements

* Windows, and Awesomenauts from Steam (build 423, "Version 5.0.1a").
* Python 3.10 or newer. The exporter, the command-line tool and the GUI only need the standard library.
* For fast offline searches with 64-bit Python, put the release file `replay_index.dll` in
  the `exporter` folder or run `exporter\build_index.bat`. The Python reader works without it.
* PyInstaller builds the one-file app. Pillow is only needed for screenshot generation.

* The exporter DLL: download `xinput1_3.dll` from the releases into `exporter\`, or build it (below).
* About 2 GB of free RAM per game instance that exports.

Steam doesn't have to be running; see [Steam and offline mode](HOW_IT_WORKS.md#steam-and-offline-mode).

## 1. Build the exporter DLL (optional)

Needs Visual Studio 2022 (Community is fine) with **Desktop development with C++**.

```text
exporter\build.bat
```

This compiles `exporter\nauts_export.c` with the 32-bit MSVC compiler into `exporter\xinput1_3.dll`
(the game is a 32-bit program). `build.bat` expects Visual Studio 2022 Community in its default location;
for other editions, edit the `vcvarsall.bat` path in it.

## 2. Find the game

The game folder is found automatically in the default Steam folder and in every other Steam library
(`steamapps\libraryfolders.vdf`). Otherwise pass `--game-dir "D:\Games\Awesomenauts"` to every command or set
the environment variable `NAUTS_GAME_DIR`. Check with:

```text
python -m nautsexport status
```

## 3. Install the exporter into the game

`export` does this automatically; by hand:

```text
python -m nautsexport install
```

The game's own `xinput1_3.dll` (the Xbox controller library it ships with) is renamed to
`xinput1_3_orig.dll`, and the exporter is copied in as `xinput1_3.dll`. The exporter forwards every XInput
call to the original, so controllers keep working. Unless the game is started with `-nautsjob` or
`-nautsserver`, the exporter changes nothing in the game. The only thing it does on a normal start is
unmute the game's sound if an earlier, muted export was killed before it could do that itself.

## 4. Give the game a modern ffmpeg

The game ships a 2015 ffmpeg that can only write MPEG-1. Install a modern one for MP4 output (the default
`nvenc` quality and the x264 options):

```text
python -m nautsexport ffmpeg download     # the gyan.dev "essentials" build, ~100 MB
python -m nautsexport ffmpeg install      # or copy the ffmpeg on PATH (or --ffmpeg C:\path\ffmpeg.exe)
```

Details in [FFMPEG.md](FFMPEG.md).

## Running the GUI from source

```text
python gui\nauts_gui.py
```

## Building the one-file app

Use 64-bit Python and build both DLLs. The offline index runs inside Python.
The separate 32-bit exporter runs inside the game during video rendering.

```text
exporter\build_index.bat
python -m pip install pyinstaller
python installer\build_app.py
```

The result is `dist\Nauts Replay Exporter.exe`: the GUI, the package, the exporter DLL and the close-call
script and resource names in one file. See [gui/README.md](../gui/README.md#packaged-app) for what it does
when started.

## Removing everything

```text
python -m nautsexport uninstall           # puts the game's own xinput1_3.dll back
python -m nautsexport ffmpeg remove       # removes the ffmpeg the tool installed
```

Or let Steam *Verify integrity of game files*. The installed app is removed from Windows **Settings > Apps
> Installed apps**; that also takes the exporter out of the game folder, but leaves the ffmpeg it installed
and the data folders below.

## What the tool changes on your PC

* **Game folder:** `xinput1_3.dll` / `xinput1_3_orig.dll` and `Data\ReplayEncoder\ffmpeg-gpl\`. Videos
  are written to `Data\ReplayEncoder` first and then moved to your output folder.
* **Never changed:** your replays (`Data\Replays` is only read), the replay index, `Config.txt` and the save
  game. Export runs switch off the game's save-game writing, so parallel instances can't damage your profile.
* **`%LOCALAPPDATA%\nautsexport\`:** export-server queues, close-call records, the cached game icon.
* **`%APPDATA%\nautsexport\`:** GUI presets and last-used settings.
* **The app** installs to `%LOCALAPPDATA%\Programs\Nauts Replay Exporter` with Start-menu and desktop
  shortcuts and an *Installed apps* entry (no administrator rights).
