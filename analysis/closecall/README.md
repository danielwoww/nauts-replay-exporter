# Close-call analysis

Finds "close call" kills in replays of versions 414–423 by reading the game's **recorded replay data**:
single kills, kills where the final hit did just enough damage, kills while the player was on low health,
and Evil Eye (skillshot) kills. The rules are made for Ayla; other characters would need their own ability
rules.

The desktop app runs this for you (*Find close calls* in the Moments tab, see
[GUIDE.md](../../docs/GUIDE.md#close-calls)); the app includes Frida. From the command line:

```text
pip install frida
python analysis\closecall\closecall.py extract --class Vampire [--player NAME] [--limit N]
python analysis\closecall\closecall.py analyze -o moments.json [--player NAME]
```

```python
import nautsexport as nx
clips = nx.finders.closecall_clips("moments.json", nx.game.replays_dir(nx.game.game_dir()),
                                   kinds=("just_enough", "low_hp_player", "skillshot_kill"), pre=6, post=3)
nx.export(clips, nx.Settings())
```

| option | |
|---|---|
| `--player NAME` | whose kills (default: the player who recorded each replay) |
| `--class C` | `extract`: only replays where that player played this class (internal name, default `Vampire` = Ayla) |
| `--replay NAME ...` / `--replay-file FILE` | only these replay folders (a file has one name per line) |
| `--limit N` / `--force` | `extract`: read at most N replays / read again even if a record exists |
| `--window WxH` / `--show` | `extract`: game window size (default `480x270`, in the screen corner behind other windows) / a normal window |
| `-o FILE` | `analyze`: the results file (default `moments.json`) |

`extract` reads each replay once and stores a record per replay in `%LOCALAPPDATA%\nautsexport\closecall\`;
`analyze` classifies the kills from those records in seconds. Reading takes about 30 seconds per replay. The
reader restarts the game every 12 replays, because the game's parser fails after 25–40 replays in one
instance. Steam isn't needed.

## How it works

Replays don't store pictures, but they do store **recorded state per character**: health and max-health
tracks, every damage number (value, type, source, target), and animation, effect and skill-button tracks.
The extractor starts a game instance with an empty exporter job, holds its game thread with Frida, and calls
the game's own block parser (`0x7cced0`, thiscall(context, replay version)) on every `.b` chunk. Then it
walks the parsed records:

| offset | |
|---|---|
| block+0xa8 | vector of entries; entry+0x54 = vector of records (one per character life in the block) |
| record +0x10/+0x20 | start/end time (relative to the block); a death = a record ending inside a block |
| record +0x70 / +0xb8 / +0x1b4 | player name / class / id |
| record +0x2ec / +0x2fc | max-HP / HP tracks (time, value); other players' HP is stored in steps of 10 |
| record +0x324 | animation track (24-byte entries: time, animation id, …) |
| record +0x330 | damage-number events: +0xc time, +0x14 value, +0x24 type (0 BeingHealed, 1 BeingDamaged, 2 Healing, 3 Damaging, 4 SolarGained, 5 BeingDotted, 6 Dotting), +0x28 source, +0x34 target |
| record +0x33c | effect events: +0xc start, +0x1c end, +0x20 id |

`names_423.json` maps animation and effect ids to names (dumped from the game's name tables).

## What the kinds mean

* `single`: no other kill by the player within 5 s (the same rule as `events.multikills`).
* `just_enough`: the final hit's overkill is between −10 and max(10, 15 % of the final frame's damage). The
  victim's HP before the hit = the last HP sample minus later damage numbers; damage numbers are uncapped,
  so the overkill is real. `hp_estimate_unreliable` marks kills with overkill < −10 (teammate damage, lag).
* `low_hp_player`: the player had at most 20 % HP (their own HP is exact).
* `skillshot_kill`: an Evil Eye ("Bolas") hit at least 2.2× the median of nearby hits, 0.1–1.0 s after a
  `CH_VAMPIRE002_BOLASAIM*` animation. `ability` also tells `attack` (hits with a lifesteal heal number) and
  `rage` (hits without one during the blood-cloud effect) apart; these are heuristics.
* `ability_kill`: the finishing hit was Evil Eye or came during the blood cloud (`rage`).

The extracted death time rounds down to the kill-feed second for 99.3 % of kills, and clips start from the
exact (sub-second) death time.
