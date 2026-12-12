# Command-line usage

All commands: `python -m nautsexport [--game-dir DIR] <command> ...`. Add `-h` to any command for its
help. The installed app has the same commands: `"Nauts Replay Exporter.exe" --cli <command> ...`.

| command | what it does |
|---|---|
| `status` | game folder, exporter installed?, ffmpeg status, number of playable replays |
| `replays [--player N] [--character C]` | list replays: map, length, replay ID, who recorded it and as what |
| `find multikills\|kills\|deaths ...` | search the kill feeds and write a clip list (JSON) |
| `export clips.json ...` | export a clip list with the game's encoder |
| `install` / `uninstall` | put the exporter DLL into the game folder / restore the original |
| `ffmpeg status\|download\|install\|remove\|custom` | manage the ffmpeg the in-game encoder uses ([FFMPEG.md](FFMPEG.md)) |
| `server start\|stop\|status` | keep game instances running and feed them jobs ([below](#export-server)) |
| `repair-splits [ID ...] [--dry-run]` | merge matches recorded as two replays into one playable replay, and give 3.2.8 replays a replay ID (`export` does it automatically; [below](#matches-recorded-as-two-replays)) |

`--all-versions` also lists replays of game versions the exporter can't play.

Characters can be given by their in-game name (`ayla`, `"sheriff lonestar"`) or by the internal class name
in the replay files (`Vampire`, `Cowboy`).

## find

```text
python -m nautsexport find multikills --player YourName --character ayla --min-kills 2 -o clips.json
python -m nautsexport find kills --character ayla --pre 6 --post 3 -o kills.json
python -m nautsexport find deaths --player YourName -o deaths.json
python -m nautsexport find multikills --character ayla --overview -o with_stills.json
```

| option | default | |
|---|---|---|
| `--player NAME` | whoever recorded each replay | whose kills (or deaths) |
| `--character C` | any | only replays where that player played C |
| `--min-kills N` | 2 | multikills: 2 = doubles and up, 3 = triples and up |
| `--window S` | 5 | multikills: most seconds between two kills (the game's own rule) |
| `--pre S` / `--post S` | 8 / 4 | the clip starts S before the first kill and ends S after the last |
| `--camera MODE` | follow | camera for the clips (see `export`) |
| `--overview` | off | also add a 2-second whole-map shot (plus a PNG) of every moment |
| `-o FILE` | | the clip list to write |

## export

```text
python -m nautsexport export clips.json -o clips --workers 2 --mute-game
python -m nautsexport export clips.json --track-character ayla --quality x264-high --fps 30 --resolution 1280x720
python -m nautsexport export clips.json --camera overview --snapshot 1 --no-chat --no-minimap
python -m nautsexport export clips.json --camera position --x 11 --y 0.7 --zoom 8
python -m nautsexport export clips.json --camera frame --frame-size 3 --speed 0.5
```

**What to film**

| option | |
|---|---|
| `--track-player NAME` | follow this player in every clip (clips from replays without them are skipped) |
| `--track-character C` | follow whoever plays character C in each replay (the recording player first) |
| `--camera MODE` | `follow` (a player), `auto` (the game's automatic director), `auto-red`, `auto-blue`, `position` (fixed), `overview` (fixed, the whole map), `frame` (fixed, fitted around the fight) |
| `--x X --y Y --zoom W` | `position`: centre of the view and its visible width ([coordinates](#fixed-camera-coordinates)) |
| `--frame-size W` | `frame`: always this width; only the location is measured |
| `--frame-min W` / `--frame-max W` / `--frame-margin M` | `frame`: smallest width (2.4), widest automatic width (3.2; 0 = up to the whole map), room around the players (1.1) |
| `--snapshot S` | also save a PNG S seconds into every clip |
| `--speed X` | playback speed while recording: `0.5`, `0.25`, `0.125` = slow motion, `2`, `4`, `8` = fast. A clip covers `duration` replay seconds and the video lasts `duration / X` |

**Video**

| option | default | |
|---|---|---|
| `--quality` | `nvenc` | the in-game encoder: `nvenc` (H.264 MP4 on an NVIDIA GPU), `x264-high`, `x264-average`, `mpeg-optimal`, `mpeg-high`, `mpeg-low`, `custom`. nvenc and x264 need a full ffmpeg (`ffmpeg download`) |
| `--cq` | 21 | nvenc quality (lower = better and bigger) |
| `--encoder-flags` | | replace the encoder flags completely (HEVC, AMD or Intel encoders …; see [FFMPEG.md](FFMPEG.md)) |
| `--fps` | 60 | 24, 30 or 60 |
| `--resolution` | 1920x1080 | 640x360 … 3840x2160 (the in-game list) |
| `--convert` | `auto` | re-encode the game's file to H.264 MP4: `auto` (only MPEG-1 output), `nvenc`, `x264`, `none` |
| `--crf` | 21 | conversion quality (lower = better and bigger) |

**In-game checkboxes**, each with an on/off switch (default in brackets): `--minimap` [on], `--chat` [on],
`--topbar` [off], `--gameplay-messages` [on], `--bought-items` [off], `--skill-dock` [on], `--music` [off],
`--sound` [on]. For example `--no-chat --topbar`.

**Running**

| option | |
|---|---|
| `-o DIR` | output folder (default `clips`); `results_*.json` and the job files and logs (`_jobs\`) go there too |
| `--workers N` | game instances in parallel; each takes whole replays. 2–3 is sensible, ~1.8 GB RAM each |
| `--server` | send the job to running export servers instead of starting the game |
| `--window WxH` | run the game in a window of that size (e.g. `960x540`); the videos keep `--resolution` |
| `--hidden` | hide the game window completely (combine with `--window`) |
| `--mute-game` | mute the game's speakers while it exports; the videos keep their sound (`--no-sound` leaves it out of the videos) |
| `--offline-wait S` | Steam running but its servers not answering: wait S seconds (default 20), then continue offline |
| `--no-clean-start` | don't reload a replay that already played past a clip's start ([why](HOW_IT_WORKS.md#clean-start)) |
| `--ids ...` / `--limit N` / `--skip-existing` | export only part of a list |

`export` writes `results_<time>.json` with the file, status and timing of every clip. A clip with status
`dialog` recorded the game's "Connecting to Steam" popup; export it again.

### Export server

Starting the game takes about 45 seconds per export run. A server pays that once:

```text
python -m nautsexport server start --count 2      # 2 game instances, waits until both are ready
python -m nautsexport export clips.json --server  # as often as you like
python -m nautsexport export more.json --server --speed 0.5
python -m nautsexport server status
python -m nautsexport server stop
```

`server start` also takes `--window WxH`, `--hidden` and `--offline-wait S`; muting is set per export
(`export --server --mute-game`).

Each server is `Awesomenauts.exe -nautsserver <queue>`, with its queue folder in
`%LOCALAPPDATA%\nautsexport\server\`. It runs every `*.job` file that appears in its queue (oldest name
first), writes `<job>.log` and `<job>.result`, renames the job to `*.job.done` and waits for the next. A file
named `quit` stops it. You can drop job files in by hand: write them under a temporary name, then rename
them to `.job`.

### Fixed camera coordinates

`position` uses the game's world units: the view centre (`x`, `y`, with y pointing up) and the visible
**width** (`zoom`); the height is width × 9/16. For reference, the normal follow view is 1.96 units wide and
Sorona is about 19 × 4 units. The game keeps the view inside the map's camera boundaries and won't go
narrower than max(1.96, map height × 16/9). Every positioned clip reports its map's boundaries in
`results_*.json` (`"map_bounds": [left, right, top, bottom]`).

`overview` computes the whole-map view itself. `frame` measures where the player and the victims (for a
death: the killer) are around each kill and fits a still camera around them; it adds about 1 second per
measured point, and `results_*.json` reports the camera it used (`"frame": {"x", "y", "zoom"}`). How the
measurement works and how well it does: [HOW_IT_WORKS.md](HOW_IT_WORKS.md#cameraframe).

## Matches recorded as two replays

![A double kill from the second part of such a match, exported after the repair](screenshots/replay_repair_clip.jpg)

When the player who records disconnects (or the game crashes) and rejoins, the game writes the match as **two
replay folders with the same replay ID**: part 1 up to the disconnect, part 2 from the rejoin to the end, both on
the match clock. The game finds replays by ID and opens one part, so moments in the other part can't be exported:
the replay viewer shows "no further data for this replay" and the export times out.

**`export` repairs these automatically:** before it starts the game, it merges every such match that a clip
in the list comes from (the log says so). To list or merge them yourself:

```text
python -m nautsexport repair-splits --dry-run        # list them
python -m nautsexport repair-splits                  # merge all of them (or give the replay IDs to merge)
```

A merge writes one new folder per match with a new replay ID: the blocks of both parts, the kill feed of
both, and a `Replays.info` with both parts' players. The game plays it like a replay with a gap. The original
folders are not changed. The merges are listed in `Data\Replays\nautsexport_merged.json`; `find` then skips
the two parts, and clip names stay the same as before (they use the part folder's date). `export` loads clips of
either part from the merged replay, and picks the player to follow only after jumping to the clip
(`refollow=1`: the player exists once per part, and the one from part 1 is gone after the gap; with
`camera=frame` it jumps there before measuring, for the same reason). Pairs where one
part is empty (under a second) are skipped; whether the game opens the right part for those is untested.

### Replays without a replay ID (3.2.8)

Replays recorded before version 4 (3.2.8 = version 317) have no replay ID, so the game can't be told to open
them, although the current game still plays them. `export` writes a copy with a new replay ID next to such a
replay before it starts the game (the log says so) and lists it in the same file; `repair-splits` does it for all
of them. Clip names stay the same (the original folder's date), and the original is not changed.

## Clip lists (JSON)

`find` writes them, `export` reads them, and your own scripts can make them:

```json
[
  {"id": "0001", "replay": "Replay_2026_01_31_20_15_00", "replay_id": "109775240000000000",
   "start": 106, "duration": 13, "name": "2026_01_31_20_15_00_DoubleKill_01m54s",
   "player": "YourName", "camera": "follow", "x": null, "y": null, "zoom": null,
   "snapshot": null, "meta": {"kills": [114, 115]}}
]
```

* `start` and `duration` are seconds on the replay timeline: the same clock as the kill feed
  (`Chatlog.info`) and the replay viewer's time bar.
* `replay_id` is the `replayID` attribute in the replay's `Replays.info`.
* `version` (filled in by the finders) is the replay's game version; it is needed for 4.7.2 replays.
* `frame` (optional) gives the `frame` camera its own points: `[[time, "player"], ...]`.

## Job files

`export` writes these for you, but you can also start the game with one yourself:

```text
Awesomenauts.exe -nautsjob C:\path\job.txt
```

```text
# settings for the clips that follow
player YourName
camera follow                # follow | auto | auto-red | auto-blue | position | overview | frame
position 11 0.7 8            # x y width, for camera=position
fps 60
resolution 1920x1080
codec 1                      # 0/1/2 MPEG-1 optimal/high/low, 3/4 x264 high/average, 6 custom
flags 11010101               # minimap chat topbar gameplayMessages boughtItems skillDock music sound
encoder -vcodec h264_nvenc -preset p4 -rc vbr -cq 21 -b:v 0 -pix_fmt yuv420p   # replaces codec 3's flags
speed 1                      # playback speed while recording (0.125 .. 8, powers of two)
mute 1                       # mute the game's speakers (the videos keep their sound)
offline 1                    # without Steam: close the "Connecting to Steam" popup (default 1)
offline_wait 20              # Steam running but not connected: wait this long, then close it too
frame_size 3                 # camera=frame: fixed width (also frame_min, frame_max, frame_margin)
clean_start 1                # reload a replay that already played past the clip start (default 1)
# clip <id> <replayFolder> <replayID> <startSeconds> <durationSeconds> [key=value ...]   (keys: see nauts_export.c; refollow=1 for merged replays)
clip a Replay_2026_01_31_20_15_00 109775240000000000 106 13
clip b Replay_2026_01_31_20_15_00 109775240000000000 113 2 camera=overview
clip c Replay_2026_02_14_18_30_00 109775241111111111 49 14 player=Some%20Name codec=3 flags=11111111
clip d Replay_2026_02_14_18_30_00 109775241111111111 55 4 speed=0.25
clip e Replay_2026_02_14_18_30_00 109775241111111111 60 8 camera=frame frame=66@YourName,65.7@Some%20Name
```

Values in `key=value` are URL-encoded (`%20` for a space). Clips of the same replay are exported without
reloading it. Directives for testing and development: `fix_audio 0` (the game's own sound conversion),
`fix_angles 0` (the game's own projectile angles), `angle_log 1` / `angle_force <template>` (projectile-angle
logging and identification),
`audio_gain G` (level of the sound mix, default 0.7), `dumpaudio <folder>` (raw PCM), `probe 1` (log camera
values).

The game writes `<job>.log` (progress, the player names it found, timings) and `<job>.result` (`done <id>
<file>`, `fail <id> <reason>`, `info <id> bounds L R T B`, `exit`), and quits when the job is done.

Command-line switches of the game in export mode: `-nautswindow WxH`, `-nautshidden`, `-nautsmute`,
`-nautsnooffline`, `-nautsofflinewait S`, `-nautscorner` (a small window in the screen corner, behind other
windows), and for debugging `-nautsdiag` (logs every menu action) and
`-nautsnoservers` (behave as if Steam can't reach its servers).

## Python API

```python
import nautsexport as nx

game = nx.game.game_dir()
replays = list(nx.iter_replays(nx.game.replays_dir(game), version=nx.game.PLAYABLE_VERSIONS))

r = replays[-1]
r.map, r.duration, r.local_player, [p.name for p in r.players]
nx.kills(r)                      # [Kill(time, killer, victim), ...]
nx.multikills(r, "YourName")     # [MultiKill(player, kills)], .label == "Double" ...
nx.first_blood(r), nx.killing_sprees(r)

clips = nx.finders.multikill_clips(replays, character="ayla", min_kills=3)
clips += nx.finders.overview_stills(clips)
settings = nx.Settings(workers=2, mute=True, output=nx.jobs.Path("clips"))
settings.flags.update(topbar=False, music=False)
nx.export(clips, settings)
```

To inspect a match without launching the game, use the [offline reader](../analysis/closecall/README.md).

```python
report = nx.match_report(rep)
print(report["winner"], report["players"])
shots = [m for m in report["moments"] if "skillshot_kill" in m["kinds"]]
clips = nx.finders.moment_clips(shots, rep.folder.parent, kinds=("skillshot_kill",))
```

For several matches, run `python analysis/closecall/closecall.py analyze --all-players --skillshots -o shots.json`.
Load that list with `nx.finders.closecall_clips` or the GUI's **Open results…**.

## Examples

* [`examples/ayla_multikills.py`](../examples/ayla_multikills.py): every double or triple kill as one character.
* [`examples/kill_overview_stills.py`](../examples/kill_overview_stills.py): whole-map shots and PNGs of kill moments.
* [`examples/more_examples.py`](../examples/more_examples.py): deaths, first bloods, a full match, every kill
  on one rival, and kill/death/multikill statistics per character.
