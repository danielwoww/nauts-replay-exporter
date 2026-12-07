# Usage

All commands: `python -m nautsexport [--game-dir DIR] <command> ...` (`-h` on any command for help).

## Commands

| command | what it does |
|---|---|
| `status` | game folder, exporter installed?, ffmpeg status, number of playable replays |
| `replays [--player N] [--character C]` | list replays (map, length, replay ID, who recorded it and as what) |
| `find multikills\|kills\|deaths ...` | search kill feeds and write a clip list (JSON) |
| `export clips.json ...` | export a clip list with the game's encoder |
| `install` / `uninstall` | put the exporter DLL in the game folder / restore the original |
| `ffmpeg status\|install\|remove\|custom` | manage the ffmpeg the in-game encoder uses ([FFMPEG.md](FFMPEG.md)) |
| `server start\|stop\|status [--count N]` | keep game instances running and feed them jobs (see "Export server") |

`--all-versions` lists replays from other game builds too (they cannot be exported by build 423).

### find

```text
python -m nautsexport find multikills --player YourName --character ayla --min-kills 2 -o clips.json
python -m nautsexport find kills --character ayla --pre 6 --post 3 -o kills.json
python -m nautsexport find deaths --player YourName -o deaths.json
python -m nautsexport find multikills --character ayla --overview -o with_stills.json
```

| option | default | |
|---|---|---|
| `--player NAME` | the player who recorded each replay | whose kills |
| `--character C` | any | only replays where that player played C (`ayla`, or internal class names like `Vampire`) |
| `--min-kills N` | 2 | multikills: 2 = doubles and up, 3 = triples and up |
| `--window S` | 5 | multikills: max seconds between kills (matches the game's announcements) |
| `--pre S` / `--post S` | 8 / 4 | clip starts S before the first kill / ends S after the last |
| `--camera` | follow | camera for the clips (see below) |
| `--overview` | off | also add a 2-second whole-map shot (+ PNG) of every moment |

### export

```text
python -m nautsexport export clips.json -o clips --workers 2
python -m nautsexport export clips.json --track-character ayla --quality x264-high --fps 30 --resolution 1280x720
python -m nautsexport export clips.json --camera overview --snapshot 1 --no-chat --no-minimap
python -m nautsexport export clips.json --camera position --x 11 --y 0.7 --zoom 8
```

**What to film**

| option | |
|---|---|
| `--track-player NAME` | follow this player in every clip (clips from replays without them are skipped) |
| `--track-character C` | follow whoever plays character C in each replay (prefers the recording player) |
| `--camera MODE` | `follow` (a player), `auto` (the game's automatic director), `auto-red`, `auto-blue`, `position` (fixed), `overview` (fixed, whole map), `frame` (fixed, fitted around the fight - see below) |
| `--x X --y Y --zoom W` | for `position`: centre of the view and visible width, in world units (see below) |
| `--snapshot S` | also write a PNG S seconds into every clip |
| `--speed X` | playback speed while recording: `0.5`, `0.25`, `0.125` = slow motion, `2`, `4`, `8` = fast. The clip covers `duration` replay seconds, the video lasts `duration / X` |

**Video**

| option | default | |
|---|---|---|
| `--quality` | `nvenc` | in-game encoder: `nvenc` (GPU H.264 MP4, no re-encode), `x264-high`, `x264-average`, `mpeg-optimal`, `mpeg-high`, `mpeg-low`, `custom`. nvenc/x264 need `ffmpeg install` |
| `--cq` | 21 | nvenc quality (lower = better, bigger) |
| `--encoder-flags` | | replace the encoder flags completely (e.g. HEVC, AMD/Intel encoders), see FFMPEG.md |
| `--fps` | 60 | 24, 30, 60 |
| `--resolution` | 1920x1080 | 640x360 … 3840x2160 (the in-game list) |
| `--convert` | `auto` | re-encode the game's file to H.264 MP4: `auto` (only MPEG-1 output), `nvenc`, `x264`, `none` |
| `--crf` | 21 | conversion quality, lower = better and bigger |

**The in-game checkboxes** — each has an on/off switch (defaults in brackets):
`--minimap` [on], `--chat` [on], `--topbar` [off], `--gameplay-messages` [on], `--bought-items` [off],
`--skill-dock` [on], `--music` [off], `--sound` [on]; e.g. `--no-chat --topbar`.

**Running**

| option | |
|---|---|
| `-o DIR` | output folder (default `clips`); a `results_*.json` and the job files/logs (`_jobs/`) go there too |
| `--workers N` | game instances in parallel (each takes whole replays; 2–3 is sensible, ~1.8 GB RAM each) |
| `--server` | send the job to running export servers instead of starting the game |
| `--window WxH` | run the game windowed at that size (e.g. `960x540`) instead of the `Config.txt` mode; videos keep `--resolution`, `Config.txt` is not changed |
| `--hidden` | hide the game window (no window, no taskbar button) while it exports; combine with `--window` |
| `--mute-game` | mute the game's sound output while it exports (its per-app volume-mixer switch); **the videos keep their sound** (use `--no-sound` to leave sound out of the videos) |
| `--frame-size W` / `--frame-min W` / `--frame-margin M` | `camera=frame`: fixed width / smallest width / room around the players (see below) |
| `--realtime` | experimental: hold the game to real time while recording (one frame per 1/fps s, via the frame writes to ffmpeg) - try it if a clip's sound is choppy; exports take about as long as the clip |
| `--no-clean-start` | don't reload a replay that already played past a clip's start (with gameplay messages on, later kill messages would show at the clip start) |
| `--offline-wait S` | Steam running but the game can't reach its servers: wait `S` seconds (default 20) at the menu, then close the "Connecting to Steam" popup anyway (offline mode) |
| `--ids ...` / `--limit N` / `--skip-existing` | export part of a list |

### Export server

Starting the game takes ~45 s per export run. A server pays that once:

```text
python -m nautsexport server start --count 2      # 2 game instances, waits until both are ready
python -m nautsexport export clips.json --server  # as often as you like
python -m nautsexport export more.json --server --speed 0.5
python -m nautsexport server status
python -m nautsexport server stop
```

`server start` also takes `--window WxH`, `--hidden` and `--offline-wait S`. Muting is per job
(`export --server --mute-game`).

Each server is `Awesomenauts.exe -nautsserver <queue>` (queues in `%LOCALAPPDATA%\nautsexport\server\`); it
processes every `*.job` file dropped in its queue (oldest name first), writes `<job>.log` / `<job>.result`,
renames the job to `*.job.done` and waits. A file named `quit` in the queue stops it. You can drop job files
in by hand too (write to a temporary name and rename to `.job`).

### Fixed camera coordinates

The free camera uses the game's world units: the view centre (`x`, `y`, y pointing up) and the visible
**width** (`zoom`); the height is width × 9/16. The game clamps the view to the map's camera boundaries
and enforces a minimum width of max(1.96, map height × 16/9). `overview` computes the whole-map view
automatically. Every exported positioned clip reports its map's boundaries in `results_*.json`
(`"map_bounds": [left, right, top, bottom]`), e.g. `Multiplayer4`-style maps are roughly 19 × 4 units.
For reference, the normal follow view is 1.96 units wide.

### `camera=frame`: a fixed camera fitted around the fight

You don't have to pick coordinates yourself: with `--camera frame` (in `find` or `export`, or the GUI's camera
list) every moment gets a fixed camera that shows the player and the victims (for a death: the killer).
Before recording a clip the exporter jumps the replay to just before each kill, follows each of those
players for a second and notes where the camera is: the player's position 2 s before and at each kill, each
victim 1 s and 0.3 s before its death. The follow camera trails the player a little (more while jumping) and
stops half a view from the map edges, so each reading counts as an area (0.35 sideways, 0.25 down, 0.5 up;
all the way to the edge when the camera was at its limit), and a point more than 1.6 units from the others
(a fall, a teleport) is left out. The clip is then recorded with a fixed camera around those areas:
width = `--frame-margin` (1.1) × their size, kept between `--frame-min` (2.4) and `--frame-max` (3.2) units -
the follow view is 1.96, so it stays close to the normal game view (`--frame-max 0` allows up to the whole
map). If the fight doesn't fit, the camera centres on where most of the points are. Measuring costs about
1 s per point (about 8 s for a double kill), plus a reload of the replay (see *clean start* below).
Tested on 10 double/triple kills spread over all six maps: 8 framed well at the default size, 1 with the
action at the edge, 1 (a spread-out fight with a player dropping far down) mostly missed.
`results_*.json` reports what was used (`"frame": {"x", "y", "zoom"}`).
Clips can also give their own points: `"frame": [[time, "player"], ...]` in the clip list, or
`frame=661@Player,660.7@Other%20Player` in a job file. Note that the follow camera trails a little behind
fast jumps, and a fixed camera can't follow the fight around: it frames the moments around the kills.

**Fixed size, automatic location:** `--frame-size 3` (job file `frame_size 3`; in the GUI: camera `frame` and
a value in the *zoom* field) keeps every clip at exactly that width and only measures where the fight is,
so a series of clips all have the same "zoom".

### Leftover gameplay messages (clean start)

The big centre-screen messages ("X has killed Y!", "Double Kill") remember the game time they appeared at.
After the replay jumps *back*, they stay on screen until the replay passes that time again, so a clip that
starts after the replay already played further (the `frame` measurements play the kills themselves; an
earlier clip of the same match may end after this one starts) would show the kill messages of its own
future at the start. With *gameplay messages* on, the exporter therefore loads the replay again in that case
(about 5 s). Jumps forward are harmless, so ordinary clips don't need it. `--no-clean-start` (job file
`clean_start 0`) turns it off.

## Clip lists (JSON)

`find` writes, `export` reads, and your scripts can produce a list of clips:

```json
[
  {"id": "0001", "replay": "Replay_2026_04_30_19_17_11", "replay_id": "109775243519868624",
   "start": 106, "duration": 13, "name": "2026_04_30_19_17_11_DoubleKill_01m54s",
   "player": "YourName", "camera": "follow", "x": null, "y": null, "zoom": null,
   "snapshot": null, "meta": {"kills": [114, 115]}}
]
```

`start`/`duration` are seconds on the replay timeline — the same clock as the kill feed (`Chatlog.info`)
and the in-game time bar. `replay_id` is the `replayID` attribute of the replay's `Replays.info`.

## Job files (what the DLL reads)

`export` writes these for you, but you can also run the game directly:

```text
Awesomenauts.exe -nautsjob C:\path\job.txt
```

```text
# defaults for following clips
player YourName
camera follow                # follow | auto | auto-red | auto-blue | position | overview | frame
position 11 0.7 8            # x y width for camera=position
fps 60
resolution 1920x1080
codec 1                      # 0/1/2 MPEG1 optimal/high/low, 3/4 x264 high/average, 6 custom
flags 11010101               # minimap chat topbar gameplayMessages boughtItems skillDock music sound
encoder -vcodec h264_nvenc -preset p4 -rc vbr -cq 21 -b:v 0 -pix_fmt yuv420p   # flags for codec 3
speed 1                      # playback speed while recording (0.125 .. 8, powers of two)
offline 1                    # default: without Steam, close the "Connecting to Steam" popup (0 = leave it)
offline_wait 20              # Steam running but not connected at the menu: wait this long, then close it too
mute 1                       # mute the game's sound output while exporting (videos keep their sound)
# clip <id> <replayFolder> <replayID> <startSeconds> <durationSeconds> [key=value ...]
clip a Replay_2026_04_30_19_17_11 109775243519868624 106 13
clip b Replay_2026_04_30_19_17_11 109775243519868624 113 2 camera=overview
clip c Replay_2026_04_18_14_34_34 109775242304916312 49 14 player=Some%20Name codec=3 flags=11111111
clip d Replay_2026_04_18_14_34_34 109775242304916312 55 4 speed=0.25
```

Steam doesn't have to be running: the DLL then closes the game's "Connecting to Steam" popup itself
(offline mode, logged as `connection popup: running main.connectingAtStart = false`). Extra switches:
`-nautswindow WxH`, `-nautshidden`, `-nautsnooffline`, `-nautsofflinewait S`, `-nautsmute`, `-nautsdiag`
(logs every menu action as it runs), `-nautsnoservers` (testing: the game behaves as if Steam can't reach its
servers).

The game writes `<job>.log` (progress, player names found, timings) and `<job>.result`
(`done <id> <file>`, `fail <id> <reason>`, `info <id> bounds L R T B`, `exit`) and quits when done.
Clips of the same replay are exported in one go without reloading it.

## Python API

```python
import nautsexport as nx

game = nx.game.game_dir()
replays = list(nx.iter_replays(nx.game.replays_dir(game), version=nx.game.SUPPORTED_BUILD))

r = replays[-1]
r.map, r.duration, r.local_player, [p.name for p in r.players]
nx.kills(r)                      # [Kill(time, killer, victim), ...]
nx.multikills(r, "YourName")     # [MultiKill(player, kills)], .label == "Double" ...
nx.first_blood(r), nx.killing_sprees(r)

clips = nx.finders.multikill_clips(replays, character="ayla", min_kills=3)
clips += nx.finders.overview_stills(clips)
settings = nx.Settings(workers=2, quality="mpeg-high", output=nx.jobs.Path("clips"))
settings.flags.update(topbar=False, music=False)
nx.export(clips, settings)
```

## Close calls (recorded health and damage data)

Replays store recorded state per character: HP tracks, every damage number, animations and effects.
`analysis/closecall` reads it with the game's own parser (see its README) and classifies kills:

```text
python analysis\closecall\closecall.py extract --class Vampire      # ~0.3 s per replay (+30 s per game start)
python analysis\closecall\closecall.py analyze -o moments.json
```
```python
clips = nx.finders.closecall_clips("moments.json", nx.game.replays_dir(game),
                                   kinds=("just_enough", "low_hp_player", "skillshot_kill"), pre=6, post=3)
nx.export(clips, nx.Settings())
```

Kinds: `single`, `just_enough` (the final hit barely exceeded the victim's HP), `low_hp_player` (≤ 20 % HP),
`skillshot_kill` (Ayla's Evil Eye), `ability_kill`; clips start from the exact death time (sub-second).

## Examples

* [`examples/ayla_multikills.py`](../examples/ayla_multikills.py) — every double/triple kill as a character.
* [`examples/kill_overview_stills.py`](../examples/kill_overview_stills.py) — whole-map shots + PNGs of kill moments.
* [`examples/more_examples.py`](../examples/more_examples.py) — deaths, first bloods, a full match,
  every kill on one rival, and kill/death/multikill statistics per character.
