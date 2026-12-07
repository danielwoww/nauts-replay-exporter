# nautsexport GUI

A desktop front end for the replay exporter: browse and filter your replays, find moments (multikills,
kills, deaths, first bloods, killing sprees), tick the ones you want and export them with the game's own
encoder. Python 3.10+, standard library only (tkinter/ttk). Everything goes through the `nautsexport`
package (replay parsing, kill feed, finders, `jobs.export`, export server); the GUI adds no parsing of its own.

## Run

From the repository root:

```text
python gui\nauts_gui.py                      # default game folder (NAUTS_GAME_DIR or the Steam path)
python gui\nauts_gui.py --game-dir "D:\Games\Awesomenauts"
python gui\nauts_gui.py --selftest           # build the window, load replays, filter, search, exit 0/1
python gui\nauts_gui.py --autoclose 5        # open the normal window and close it after 5 s
```

The script adds the repository root to `sys.path` itself, so no install is needed. Steam doesn't have to
be running (exports use offline mode then); the status bar shows whether it is.

**Packaged app.** `python installer\build_app.py` (needs `pip install pyinstaller`) builds
`dist\Nauts Replay Exporter.exe`: the GUI, the package, the exporter DLL and the close-call script in one
file. Started from anywhere but `%LOCALAPPDATA%\Programs\Nauts Replay Exporter` it offers to install itself
there (Start-menu and desktop shortcuts, an "Installed apps" entry whose Uninstall runs `--uninstall`);
see `setup_app.py`. Extra entry points of the .exe: `--cli <nautsexport command>` (the command-line tool) and
`--closecall extract|analyze ...` (used by the GUI's close-call buttons). The user guide with screenshots is
[docs/GUIDE.md](../docs/GUIDE.md).

**Setup window** (*Setup...* button; opens by itself when the exporter or a full ffmpeg is missing): finds
the game (also in other Steam library folders), installs/removes the exporter DLL, downloads ffmpeg
(gyan.dev "essentials" build) or uses a picked `ffmpeg.exe`. If the chosen quality isn't available on the
PC (e.g. `nvenc` without an NVIDIA card), the GUI switches to the best one that is and says so in the log.

**Character names** are shown as the game shows them (Ayla, Sheriff Lonestar, ...); the internal class
names from the replay files (Vampire, Cowboy, ...) are still accepted when typed.

## Features

**Toolbar / status bar.** Game folder (Browse..., Reload replays). The status bar shows whether the game
folder was found, whether the exporter DLL is installed (`export` installs it automatically), the ffmpeg the
in-game encoder uses (`game.ffmpeg_status`: full build with nvenc/x264, or the game's MPEG-1-only one),
whether Steam is running, and the number of replays (all / playable).

**1 Replays.** All replays in `<game>\Data\Replays` load in a background thread with a progress bar (~2 s
for 2,200 replays). The table shows date, map, length, version, local player, character and whether build
423 can play the replay (`game.PLAYABLE_VERSIONS`). Click a heading to sort, click again to reverse.
Filters:

* player name contains (any player in the match)
* character: dropdown of every class name in your replays, labelled with the in-game aliases the package
  knows (`Vampire (ayla)`); you can also type an in-game name. By default the matching player (or the
  player who recorded the replay) must have played it; tick *played by anyone* to widen that.
* map, date range (YYYY-MM-DD), version, *playable only* (on by default)

Select rows (Ctrl/Shift-click) to search only those replays, or to add their whole matches to the moment list.

**2 Moments.** Searches the filtered (or selected) replays in a background thread, with the package's
finders: `multikill_clips` (min kills, window), `kill_clips` (kills, and deaths with `deaths=True`), plus
first bloods and killing sprees (from `events.first_blood` / `events.killing_sprees`). *Track player* /
*character* go to `finders.resolve_player` (empty = whoever recorded the replay); *pre/post* set the
clip around the moment. Results: replay, time (mm:ss), kind, victims (or killer for deaths), player,
camera, clip start and length. Click the ☐ column (or press Space) to tick a row. Click its heading to
tick all or none. Other buttons: check all / none / highlighted, remove checked. The count line shows
how many are ticked, per kind.

* **+ overview stills for checked**: `finders.overview_stills`, a 2-second whole-map shot plus a PNG
* **+ whole matches for checked**: `finders.match_clip` for each replay of the ticked moments
* **Save checked as clip list... / Load clip list...**: `jobs.save_clips` / `jobs.load_clips`. The
  file works with `python -m nautsexport export clips.json`.
* *add to the list* keeps the current list when you search again. Ids and output names stay unique,
  because `export()` keys its results on the clip id. Every finder (and `closecall_clips`) restarts its
  ids at `0001` / `cc0001`, so the GUI renumbers ids whenever lists are merged.
* Clips the GUI builds itself (first bloods, killing sprees) carry `version=replay.version`, like the
  finders' clips, so replays of version 412 load correctly.

**Close calls** (frame in tab 2; uses `analysis/closecall/closecall.py` and `finders.closecall_clips`):

* **Find close calls** works on the same replays as the moment search (*all filtered replays* or *replays
  selected in tab 1*) and the same *Track player*. It writes the replay names to
  `%LOCALAPPDATA%\nautsexport\closecall\_scope.txt`, reads replays that have no record yet
  (`closecall.py extract --replay-file`: starts the game in a small 480x270 window in the screen corner, behind
  other windows (`-nautscorner`; a hidden or off-screen window made the game ~7x slower), ~30 s per replay, Steam
  not needed,
  asks first when more than 10 are new; needs `frida`), analyses them (`closecall.py analyze --replay-file -o
  moments.json`, seconds) and lists the kills of those replays. Only game versions 414-423 can be read.
* Kinds: single, just_enough, low_hp_player, skillshot_kill, ability_kill (hover them for an explanation).
  *include unreliable HP* adds kills whose HP estimate is unreliable (overkill < -10). The *Close-call details*
  column shows the kinds, overkill, the victim's naut and HP, your HP, the ability and the exact death time.
* **Advanced: results file / Load file** loads an existing moments.json (scoped the same way). Per-replay
  records (`Replay_*.json`) are refused there, and `analyze` skips broken records instead of failing.
* **Stop** kills the script and the game instances it started, nothing else.

**Explanations.** Every setting, button and checkbox has a hover explanation (`gui/tips.py`, attached by
widget text or by the variable behind an input). **Names** of characters and maps are shown as the game shows
them (Ayla, Ribbit IV, ...). **Icon:** the window uses the icon of the user's own `Awesomenauts.exe`
(extracted once to `%LOCALAPPDATA%\nautsexport\game_icon.ico`); the tool itself ships no game artwork.

**3 Export.** Every `jobs.Settings` option: quality (`QUALITY`, default nvenc), CQ, encoder flags,
fps 24/30/60, resolution (the in-game list), camera, slow motion / speed (`SPEEDS`), the eight in-game checkboxes
(`CHECKBOXES`, defaults `DEFAULT_FLAGS`), convert (auto/nvenc/x264/none), CRF, output folder, workers
(1-3) and *use running export server(s)*. Camera `(per clip)` keeps each clip's own camera, so stills stay
`overview`. Any other camera overrides all clips, like `export --camera`. x/y/zoom are enabled only for
`position`. *Snapshot PNG at S s* adds a PNG to each clip (like `--snapshot`). *Game window*
(`Settings.window`, e.g. 1280x720; empty = the game's Config.txt mode) and *hidden* (`Settings.hidden`);
both are also passed to `server.start`. *mute game sound* (`Settings.mute`, on by default in the GUI) mutes
the game's speaker output while exporting; the videos keep their sound. *Extra job lines* (`Settings.extra`): advanced raw job
directives, one per line (e.g. `probe 1`); lines starting with `#` are ignored.

* Presets are saved as JSON in `%APPDATA%\nautsexport\gui_presets\`. The last-used settings are kept
  in `_last.json` and restored at start-up.
* Export server: *Start server* (`server.start`, using the Workers count) and *Stop servers*
  (`server.stop`, after a confirmation). A status label refreshes every 5 s.
* **Export checked clips** runs `jobs.export(clips, settings, log=...)` in a background thread. Its log
  lines stream into the log pane. Progress (done/failed/total) comes from the `"<id>: <file>"` and
  `"<id>: FAILED (...)"` lines. Results list each file or failure (double-click opens a file).
  *Open output folder* opens the output folder. Clips with status `dialog` (the game's "Connecting to
  Steam" screen was recorded) are shown in orange, failures in red. **Re-export failed/dialog clips**
  exports the failed, missing and dialog clips of the last run again.
* **Cancel**: `export()` has no cancel, so the GUI does it. It sets `settings.timeout = 0`, which
  `export()` re-reads every second, so it stops waiting. Then it kills only the `Awesomenauts.exe`
  processes whose command line is `-nautsjob <output>\_jobs\...` for this export. It repeats this until
  `export()` returns, because workers start 5 s apart. Other game instances and export servers are never
  killed (in server mode Cancel only stops waiting). `export()` still writes `results_*.json`, and
  cancelled clips show as `missing`.

## Files

| file | |
|---|---|
| `gui/nauts_gui.py` | the tkinter app (entry point, `--selftest`, `--autoclose`) |
| `gui/core.py` | GUI logic without tkinter: filters, moment search, unique ids, settings/presets, `ExportRunner` (thread, progress, cancel), game-process matching |
| `gui/tests/test_gui.py` | unit tests: core against the real replay folder (read-only), every App callback with dialogs, export, server and process kills stubbed |
| `gui/tests/e2e_export.py` | one real export through `App.start_export` (1 clip, 3 s, nvenc, 640x360), or with `--closecall moments.json` one 2-second close call through the Moments tab |

```text
python -m unittest discover -s gui/tests -v
python gui\tests\e2e_export.py --out C:\temp\gui_test_out
```

## Known limitations

* Tested on Windows only (the package is Windows-only: game, DLL, `ctypes.windll`).
* Cancel finds game processes with PowerShell (`Get-CimInstance Win32_Process`), which takes about a
  second per sweep. Without PowerShell, Cancel only stops waiting.
* Cancel during the result collection of a clip (ffmpeg convert/snapshot inside `export()`) waits until
  that step ends.
* The moment table shows tens of thousands of rows (e.g. every kill in 1,000+ replays). They are
  inserted in chunks so the window stays responsive, but sorting such a list takes a moment.
* First bloods and killing sprees come from kill-feed announcements. The game doesn't announce
  everything for the player who recorded the replay, so there are few of them.
* The character dropdown only knows the in-game aliases in `replays.CHARACTERS`. Other characters
  show their internal class name.
* Moments in non-playable replays are skipped. When exporting a loaded clip list that contains them,
  the GUI offers to skip them.

* `Settings.player` (a default player for clips without one) and `Settings.timeout` are not shown in
  the panel. Clips always carry their player from the search, and the timeout keeps its 6-hour default.
* A whole-match clip of a replay where nobody matches *Track player/character* is exported with
  camera `follow` and no player, so the game picks the camera target. Choose camera `auto` for those.

## Suggested library changes

These would let the GUI drop its workarounds:

1. **Cancel support in `jobs.export`**: e.g. a `cancel: threading.Event` argument that stops the poll
   loop and terminates the `Popen` objects it started (it has them). The GUI now sets
   `settings.timeout = 0` and finds its processes by command line.
2. **Structured progress**: a `progress(clip_id, status, result)` callback next to `log`, so callers
   don't have to parse `"<id>: <file>"` / `"FAILED"` log text.
3. **Finders for first bloods and killing sprees** (`finders.first_blood_clips`,
   `finders.spree_clips`) like `kill_clips`. The GUI builds these clips itself in `core.announcement_clips`.
4. **Unique ids across finder calls**: every finder numbers its clips from `0001`, so merging lists
   collides in `export()` (results are keyed by id). A shared counter or `id_prefix` parameter would help.
   The GUI handles this now by renumbering when lists are merged.
5. **Progress for `iter_replays`** (or a `count_replays(dir)`), and lazy finders that accept a
   per-replay callback.
6. **A typed `kind` in `Clip.meta`** (`"multikill" | "kill" | "death" | "match" | "overview"`). The GUI
   now guesses the kind from `meta` and the name.
7. **Raise a dedicated exception instead of `SystemExit`** (`game_dir`, `install_exporter`, `export`,
   `server.start`, `require_steam`). Library users in threads must catch `SystemExit` today.
8. **Snapshot / per-clip overrides in `Settings`**: `snapshot`, `x/y/zoom` and the camera override are
   applied to clips in `cli.cmd_export`. A shared helper (`jobs.apply_overrides(clips, ...)`) would keep
   the CLI and GUI consistent.
9. `RESOLUTIONS` / `FPS` / `CONVERT_MODES` / window-size constants in `jobs` (now only in `cli.py`'s
   argparse choices).
10. **`finders.closecall_clips` should set `Clip.player`**: the analysis is per player, but the clips
    leave `player` empty, so `camera=follow` has nobody to follow. The GUI fills in the tracked or
    recording player. It would also help if the hp_estimate_unreliable flag were in `meta` (the GUI
    re-derives it from `overkill < -10`).
11. **An importable close-call API** (`analysis/closecall` as a module with `extract(..., log=)` /
    `analyze(...)`, and no `game_dir()` call at import time), so the GUI doesn't have to run it as a
    subprocess.
