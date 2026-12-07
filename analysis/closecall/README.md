# Close-call analysis

Finds "close call" kills in replays of versions 414–423 by reading the game's **recorded replay data**:
single kills, kills where the final hit did just enough damage, kills while the player was on low health,
and Evil Eye (skillshot) kills — for Ayla; other characters would need their own ability rules.

```text
pip install frida
python analysis\closecall\closecall.py extract --class Vampire [--player NAME] [--limit N]
python analysis\closecall\closecall.py analyze -o moments.json [--player NAME]
python -m nautsexport ...   # or use the library:
```
```python
import nautsexport as nx
clips = nx.finders.closecall_clips("moments.json", nx.game.replays_dir(nx.game.game_dir()),
                                   kinds=("just_enough", "skillshot_kill"))
nx.export(clips, nx.Settings())
```

Without `--player` the player who recorded each replay is used. Extracted records go to
`%LOCALAPPDATA%\nautsexport\closecall\` (~0.3 s per replay plus ~30 s per game start; 247 replays ≈ 10 min).

## How it works

Replays don't re-simulate the match: they contain **recorded state per character** — health and max-health
tracks, every damage number (value, type, source, target), animation, effect and skill-button tracks. The
extractor starts a game instance with a dummy exporter job, holds its game thread with Frida, and calls the
game's own block parser (`0x7cced0`, thiscall(context, replay version)) on every `.b` chunk, then walks the
parsed records:

| offset | |
|---|---|
| block+0xa8 | vector of entries; entry+0x54 = vector of records (one per character life in the block) |
| record +0x10/+0x20 | start/end time (relative to the block); a death = a record ending inside a block |
| record +0x70 / +0xb8 / +0x1b4 | player name / class / id |
| record +0x2ec / +0x2fc | max-HP / HP tracks (time, value); other players' HP is stored in steps of 10 |
| record +0x324 | animation track (24-byte entries: time, animation id, …) |
| record +0x330 | damage-number events: +0xc time, +0x14 value, +0x24 type (0 BeingHealed, 1 BeingDamaged, 2 Healing, 3 Damaging, 4 SolarGained, 5 BeingDotted, 6 Dotting), +0x28 source, +0x34 target |
| record +0x33c | effect events: +0xc start, +0x1c end, +0x20 id |

`names_423.json` maps animation/effect ids to names (dumped from the game's name tables).

## What the kinds mean

* `single` — no other kill by the player within 5 s (same rule as `events.multikills`).
* `just_enough` — overkill of the final hit between −10 and max(10, 15 % of the final frame's damage). Victim
  HP before the hit = last HP sample minus later damage numbers; damage numbers are uncapped, so overkill is
  real. `hp_estimate_unreliable` marks kills with overkill < −10 (teammate damage / lag).
* `low_hp_player` — the player had ≤ 20 % HP (own HP is exact).
* `skillshot_kill` — Evil Eye ("Bolas"): a hit ≥ 2.2× the median of nearby hits 0.1–1.0 s after a
  `CH_VAMPIRE002_BOLASAIM*` animation. `ability` also distinguishes `attack` (hits with a lifesteal heal
  number) and `rage` (hits without one during the blood cloud effect) — heuristics.

Timing: the extracted death time floors to the kill-feed second for 99.3 % of kills. Verified visually: one
low-HP kill (HP readout matches). Known issue: after ~25–40 replays the parser fails in one instance, so the
extractor restarts the game every 12 replays.
