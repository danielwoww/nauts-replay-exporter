# Offline replay analysis

**Find kills** reads every player in scope. Use **Skillshots** and **Ability** for finishers
such as `snipe` and `evil eye`. **Apply filters** works on the loaded set, so changing player,
character, team or ability does not scan the files again. **Open results…** accepts moments
lists in JSON or gzip. For one match, click its scoreboard in **Replays** and double-click
a player. See the [illustrated guide](../../docs/GUIDE.md).

## Command line

From the repository root, with Python 3.10+ and the standard library only, try

```text
python analysis/closecall/closecall.py analyze --replay Replay_YYYY_MM_DD_HH_MM_SS --skillshots -o moments.json
python analysis/closecall/closecall.py analyze --replays-dir D:/Replays --all-players --limit 5 -o matches.json
python analysis/closecall/closecall.py timeline D:/Replays/Replay_YYYY_MM_DD_HH_MM_SS -o highlights.json
python analysis/closecall/closecall.py dump D:/Replays/Replay_YYYY_MM_DD_HH_MM_SS -o full.json.gz
```

The packaged executable accepts the same arguments after `--closecall`. The library path
defaults to the game's replay directory. Use `--replays-dir` to work with a standalone copy.
The default search covers the recorder's kills in all supported matches. Use `--player NAME`
to change the tracked player or `--all-players` for every player. For a library scan,
`--class Ayla` filters by the tracked player's character. An explicit `--replay NAME ...`
or `--replay-file FILE` (one folder name per line) sets the scope directly.

## Fast searches

The app includes the native index. From source, run `exporter\build_index.bat` with
Visual Studio 2022 Community installed and use 64-bit Python. Without the DLL the same
search uses the full Python reader. Large uncached searches use up to four workers with
the index. Use `--jobs 1` for serial reads.

`timeline` reads only the companion counters. It lists likely highlight blocks,
approximate times, counter changes and missing or invalid companions. A counter increase
can include several kills. For exact times, participants and abilities use `analyze`.
It checks the event list in every block and decodes player tracks on demand.

`analyze` caches all players' results in one `.moments-v1.json` per replay before
applying filters. `extract` creates the separate compressed player-track cache.
Both live in `%LOCALAPPDATA%/nautsexport/closecall/binary-v1` or `--data-dir DIR`.
The cache checks the folder path, replay ID, version, block and companion filenames,
sizes and modification times, including `Replays.info`. Use `--force` to rebuild if a
file was replaced with its size and timestamp preserved. A malformed main block skips its replay with a
diagnostic. A malformed companion leaves the combat tracks usable with a
`continuous_error` field. The full dump reports malformed companions as errors.

## Python API

```python
from pathlib import Path
import nautsexport as nx

folder = Path("D:/Replays/Replay_YYYY_MM_DD_HH_MM_SS")
rep = nx.read_replay(folder)
moments = nx.search_replay(rep)  # exact results, no disk cache
for m in moments:
    if "skillshot_kill" in m["kinds"]:
        print(m["time"], m["killer"], m["ability"], m["victim"], m.get("final_hit_damage"))

# After the CLI has written moments.json
clips = nx.finders.closecall_clips("moments.json", folder.parent, kinds=("skillshot_kill",))
nx.save_clips(clips, Path("skillshots.json"))
```

`nx.parse_block(bytes, game_version)` and `nx.parse_continuous(bytes)` read single files.
`nx.extract_replay(rep)` keeps player records, events and companion tracks. Use
`full=True` or `dump` for all entities, world effects, paths, animations, map state,
structure tracks, entry identifiers and remaining numeric fields. Full dumps include
account IDs. Review the data before sharing.

## Match reports

```text
python analysis/closecall/closecall.py match D:/Replays/Replay_YYYY_MM_DD_HH_MM_SS -o report.json
```

The Python equivalent is `report = nx.match_report(rep)`. The report contains `players`, `moments`,
`winner`, `base_hp`, `complete_counters`, the recording name and build. A report is an object.
Use `analyze` to produce the flat moments list for **Open results…**.

* Read both base structures in the final main block. If exactly one last HP sample is zero and
  the other is positive, the surviving side wins (0 red, 1 blue). Otherwise `winner` is null.
  These HP samples are quantized. A recording can end on a disconnect or just before destruction.
* Resolve each named life to its persistent entry before reading cumulative totals. Use the last
  value recorded for each track. Summing snapshots would count previous blocks repeatedly.
  The four 22-bit tracks after `extra` appear to be damage dealt, damage taken, healing given
  and healing received, in that order. Their magnitudes follow combat-number totals, with differences
  from rounding, missing samples and timing. Damage dealt covers all recorded targets.
  These labels are inferred. Missing samples stay unavailable, particularly for bots.
* The scoreboard groups repeated roster rows by normalized name, class and team. A shared or
  ambiguous persistent ID cannot safely supply damage totals. If the identity has multiple
  entries or companions are missing, `feed_only` marks kills and deaths from the player event list.
  This fallback excludes environmental deaths. K/D is null at zero deaths. The UI distinguishes
  an undefeated player with kills from a player with no recorded kills or deaths.
* A score is the last available sample for that player, including players who left. The number
  of skillshot finishes comes from the exact event list. The team kills in the heading count
  recorded player kills. They can differ from counters in a partial recording.

## What the recording tells us

The format uses little-endian bit order. The main and continuous readers in build 423
start at 0x7cced0 and 0x7c84ea. Format 32 uses 30-bit player IDs in build 412 and
64-bit IDs in builds 414–423. Format 27 (build 317) omits these fields and changes
several track widths. Both parsers check boundaries and allow only the final byte's
padding. The `consumed` pair gives bits read and bits available.

* Each block's `start` and `end` are seconds from the filename. Relative time keys have
  9 bits over 0–10.5 seconds, roughly 20.55 ms per step. Moment times are absolute.
* In the event section (0x7cff00), **type 11** records a kill. The two entity triples
  identify the source and target lives. The last 14 bits identify the kill icon.
  This works without chat, even when the killer is now playing a different animation.
  Non-player sources and unresolved entities remain in the block event list.
* `ability_id` is recorded. `ability_icon` uses table 18 of `names_423.json`.
  Class checks prevent a mismatched icon being assigned to a player. For example,
  Vampire icon 5771 is Bolas (Evil Eye), 5783 is Rage and 5769 is the basic attack.
  The corresponding 317 IDs 4868, 4880 and 4866 were inferred by comparing skill
  slots and icon ranges. Only a subset of 317 mappings is available. These are marked
  `inferred_317`. Unknown skills retain the ID and a null ability. Animation names use
  table 1c, upgrade names use table 20. Table names for 317 stay numeric unless mapped.
* `skillshot_kill` uses the explicit class and ability list in
  [combat.py](../../nautsexport/combat.py). It identifies the credited ability.
  It cannot distinguish direct impact from splash or delayed damage by that ability.
  `ability_kill` includes other recognized abilities. `single` excludes kills within
  five whole seconds of another kill by that player.
* Character `ev` rows contain time, value, secondary value, type, source and target.
  Types 0–6 correspond to healing received, damage received, healing given, damage
  given, solar gain, damage over time received and damage over time given. Final damage
  is inferred by matching outgoing numbers to the victim's last frame. A delayed
  source number can lag by up to one second when its value matches. Source-only
  estimates use a 50 ms tolerance. Missing evidence leaves damage unset.
* `just_enough` uses estimated victim HP and total final-frame damage. The allowed
  overkill ranges from −10 to the larger of 10 or 15% of frame damage. Remote HP can
  be quantized and shields, healing or lag can skew estimates. `low_hp_player` means
  at most 20% HP. Unreliable HP does not suppress independently recorded skill kills.
* Positions and distance use the last world-coordinate samples at the hit. Companion
  entries join through the persistent entry ID. Tracks 0–4 are interpreted as current,
  total and spent solar, kills and deaths. Track 7 contains upgrade events. A snapshot
  reflects the last available sample and can lag the kill. Unidentified tracks keep
  raw values. Numeric flags and some world-section names are provisional.

## Regression checks

Run `python -m unittest discover -s gui/tests -p test_blocks.py` without the game.
The decoder was also checked on 95 local matches across 317, 412, 414 and 419–423
(7,332 main blocks and 7,332 companions). All 33,144 previously captured player records
in 5,219 reference blocks matched on name, class, ID, life times, HP, buttons,
animations, damage events and effects. The bit counts matched too. This verifies
decoding, not every semantic label or the completeness of the skillshot list.

On the same 95 matches the native index matched the reference reader on every
event, beam, consumed bit count and named player combat track. All 2,300 player
kill records matched field for field, including 507 tagged skillshot kills.
