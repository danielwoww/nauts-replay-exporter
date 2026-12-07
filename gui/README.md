# GUI internals

The desktop app: a tkinter front end for the `nautsexport` package. How to *use* it is in
[docs/GUIDE.md](../docs/GUIDE.md); this page is for working on it. Python 3.10+, standard library only.
All replay parsing, moment finding and exporting goes through the package (`finders`, `jobs.export`,
`server`); the GUI adds no parsing of its own.

## Run

From the repository root (the script puts the root on `sys.path` itself):

```text
python gui\nauts_gui.py                      # game folder from NAUTS_GAME_DIR or the Steam libraries
python gui\nauts_gui.py --game-dir "D:\Games\Awesomenauts"
python gui\nauts_gui.py --selftest           # build the window, load replays, filter, search, exit 0/1
python gui\nauts_gui.py --autoclose 5        # open the window and close it after 5 s
```

## Files

| file | |
|---|---|
| `nauts_gui.py` | the tkinter app: the three tabs, the close-call panel, the entry points (`--cli`, `--closecall`, `--uninstall`, `--selftest`, `--autoclose`) |
| `core.py` | logic without tkinter: filters, moment search, unique ids, settings and presets, `ExportRunner` (thread, progress, cancel), close-call scoping, game-process matching |
| `setup_app.py` | installing and uninstalling the packaged app, the setup window, the game icon |
| `tips.py` | the hover explanations, attached by widget text or by the variable behind an input |
| `tests/test_gui.py` | unit tests: `core` against the real replay folder (read-only), and every app callback with dialogs, export, server and process kills stubbed |
| `tests/e2e_export.py` | one real export through the Export tab (1 clip, 3 s, nvenc, 640x360), or with `--closecall moments.json` one close call |

```text
python -m unittest discover -s gui/tests -v
python gui\tests\e2e_export.py --out C:\temp\gui_test_out
```

## Packaged app

`installer\build_app.py` builds `dist\Nauts Replay Exporter.exe` with PyInstaller: the GUI, the package, the
exporter DLL and `closecall.py` in one file. Frida is left out, so the app can analyse close-call records but
not read new replays.

* Started from anywhere except `%LOCALAPPDATA%\Programs\Nauts Replay Exporter`, it offers to install itself
  there, with Start-menu and desktop shortcuts and an *Installed apps* entry whose Uninstall runs
  `--uninstall` (`setup_app.py`).
* `--cli <command>` runs the command-line tool, `--closecall extract|analyze ...` the close-call script
  (used by the close-call buttons).
* The window icon is taken from the user's own `Awesomenauts.exe` at run time and cached in
  `%LOCALAPPDATA%\nautsexport\game_icon.ico`; the app ships no game artwork. `installer\app.ico` is a
  generic icon for the exe file itself.

## How the pieces work

* **Setup window**: opens by itself when the exporter or a full ffmpeg is missing. It finds the game (all Steam
  libraries), installs or removes the DLL, downloads ffmpeg or uses a picked `ffmpeg.exe`. If the chosen
  quality isn't available (for example `nvenc` without an NVIDIA card), the GUI switches to the best one that
  is and says so in the log.
* **Replays tab**: replays load in a background thread (about 2 s for 2,000 replays). Character and map names
  are shown as the game shows them (`replays.display_name`, `replays.map_display_name`); internal names are
  still accepted when typed.
* **Moments tab**: the package's finders (`multikill_clips`, `kill_clips`) plus first bloods and killing
  sprees, which the GUI builds itself (`core.announcement_clips`). When lists are merged, the GUI renumbers
  the ids, because `export()` keys its results on the clip id. Clips carry `version=replay.version`, so 4.7.2
  replays load correctly.
* **Close calls**: *Find close calls* writes the replay names in scope to
  `%LOCALAPPDATA%\nautsexport\closecall\_scope.txt`, runs `closecall.py extract --replay-file` for replays
  without a record (asking first when more than 10 are new), then `closecall.py analyze --replay-file -o
  moments.json`, and lists the kills of those replays. *include unreliable HP* adds kills with overkill < −10.
  *Advanced: results file* loads an existing `moments.json` and refuses per-replay records. *Stop* kills the
  script and the game instances it started, nothing else.
* **Export tab**: every `jobs.Settings` option. Camera `(per clip)` keeps each clip's own camera, so stills stay
  `overview`; any other camera overrides all clips. The zoom field is used by `position` and, as a fixed
  width, by `frame`. *Extra job lines* are raw job directives, one per line. Presets are JSON files in
  `%APPDATA%\nautsexport\gui_presets\`; the last-used settings are kept in `_last.json`.
* **Export and cancel**: *Export checked clips* runs `jobs.export(clips, settings, log=...)` in a thread and
  reads progress from its `"<id>: <file>"` and `"<id>: FAILED (...)"` log lines. `export()` has no cancel, so
  *Cancel* sets `settings.timeout = 0` (which `export()` re-reads every second) and kills only the
  `Awesomenauts.exe` processes whose command line has `-nautsjob <output>\_jobs\...` of this export, repeating
  until `export()` returns. Other game instances and export servers are never touched.
* **Re-export failed/dialog clips** exports the failed, missing and `dialog` clips of the last run again.

## Known limitations

* Windows only (game, DLL, `ctypes.windll`).
* *Cancel* finds game processes with PowerShell (`Get-CimInstance Win32_Process`), about a second per sweep.
  Without PowerShell it only stops waiting. A cancel during a clip's conversion or snapshot waits until that
  step ends.
* Tens of thousands of moments are inserted in chunks so the window stays responsive, but sorting them takes
  a moment.
* First bloods and killing sprees come from kill-feed announcements, and the game doesn't announce everything
  for the player who recorded the replay, so there are few of them.
* Moments in replays the exporter can't play are skipped; when exporting a loaded clip list that contains
  them, the GUI offers to skip them.
* A whole-match clip of a replay where nobody matches *Track player/character* has camera `follow` and no
  player, so the game picks whom to follow. Use camera `auto` for those.

Changes to the package that would remove the GUI's workarounds are listed in
[FEATURE_IDEAS.md](../docs/FEATURE_IDEAS.md#library-clean-ups-from-the-gui).
