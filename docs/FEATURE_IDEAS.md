# Feature ideas

Ideas for what to add next, roughly ordered by value and effort within each section.
[MODIFYING.md](MODIFYING.md) explains the code.

## App and usability

1. **Close calls in the downloadable app**: reading replays needs Frida, which the one-file app doesn't
   include. Better: move the extraction into the DLL as an "analyze" job mode, so no Frida is needed at all.
2. **Montage builder**: join exported clips (with a short crossfade and optional music) into one video,
   ordered by date, kill count or map.
3. **Clip naming templates**: `--name "{date}_{map}_{label}_{victims}"`.
4. **Resume and dedupe**: remember exported clips (replay ID + start + settings) so repeated runs only export
   new moments, and retry failed clips automatically.
5. **Preview**: show kill moments on a timeline with thumbnails before exporting.
6. **Code-signed app**, so Windows SmartScreen doesn't warn on first run.
7. **Auto-update**: check the releases page at start-up and offer the new version.
8. **Smaller files**: tune the encoder defaults and add a `--max-size` option.

## Finding moments

9. **More finders**: shutdowns ("The Killing Spree of X has ended"), kills on a specific character,
   turret and base kills.
10. **Close calls for other characters**: the ability rules are made for Ayla.
11. **More from the recorded data**: assists, positions, damage dealt per fight.
12. **Other game languages**: the kill-feed parser expects English game text.

## Exporter (DLL)

13. **Speed ramps**: normal speed, slow motion at the kill, normal again, by changing the speed from the frame
    hook at chosen replay times.
14. **Kill-cam and highlight-reel cameras**: the game has `ReplayHighlightReelCameraController` and a kill-cam
    panel; expose them as cameras.
15. **Camera paths**: keyframed position and zoom over a clip (for example a pan from the player to an
    overview), by moving the free camera from the frame hook.
16. **A moving `frame` camera** that follows the fight instead of a still one, and exact character positions
    instead of camera readings.
17. **More HUD options**: hide nameplates, or a clean "cinematic" mode (needs the remaining HUD toggles).
18. **Faster exports**: vsync off in export mode (about 13 % faster rendering in a test), lower background
    quality, less work while waiting.
19. **Follow a character instead of a name**: read each player's class in the HUD.

## Wider support

20. **Other game builds**: the addresses are for build 423; [MODIFYING.md](MODIFYING.md#porting-to-another-game-build)
    describes how to port them.
21. **A replay file parser**: decode the `.b`/`.c` blocks (positions, abilities) for statistics without the
    game.

## Library clean-ups (from the GUI)

The GUI works around these; fixing them in `nautsexport` would simplify it:

* **Cancel support in `jobs.export`** (a `threading.Event`) instead of the GUI killing game processes by
  command line.
* **Structured progress**: a `progress(clip_id, status, result)` callback next to `log`, instead of parsing
  log lines.
* **Finders for first bloods and killing sprees**, like `kill_clips` (the GUI builds these clips itself).
* **Unique ids across finder calls**: every finder numbers its clips from `0001`, so merged lists collide.
* **A typed `kind` in `Clip.meta`** (`multikill`, `kill`, `death`, `match`, `overview`).
* **A dedicated exception instead of `SystemExit`** in `game_dir`, `install_exporter`, `export` and
  `server.start`.
* **Shared per-clip overrides** (`snapshot`, `x/y/zoom`, camera) for the CLI and GUI, and the resolution, fps
  and convert lists as constants in `jobs`.
* **`finders.closecall_clips` should set `Clip.player`** and keep the `hp_estimate_unreliable` flag in `meta`.
* **An importable close-call API** instead of running `closecall.py` as a subprocess.
