# Old replays (4.7.2, version 412)

The current game (build 423) refuses replays recorded by build 412 ("Version 4.7.2"): loading one fills
the log with `ERROR in BitInStream: bit position out of buffer bounds` and crashes. The exporter plays them
anyway: **no conversion, no changes to your replay files**.

## Why they don't play

Found by diffing the replay readers of both executables instruction by instruction:

* Both builds write chunk format version 32 (the first 16 bits of every `.b`/`.c` file); every `.b`
  sub-reader and the `.c` reader are byte-identical between 412 and 423.
* The only bitstream difference: the **player-id field** (ReplayFormatSettings+0x38) is **30 bits** in
  412 and **64 bits** in 423 (`mov dword [esi+0x38], 0x40` at `0x7d98f0` in 423, `0x1e` in 412). The field
  appears in every `.b` chunk header and in every player record, so with the wrong width everything after
  it is misread.
* Build 423 still ships the old data (`Data\Versions\*_412.dat`) and selects it from `version="412"` in
  `Replays.info`, so the version must stay as it is.
* The "Corrupt ReplaySummary" lines in the log are only a hash mismatch in the replay index (the 412
  entries lack `enableSpawnGate`); they don't stop the exporter from loading a replay by ID.

## What the exporter does

Before loading each replay the DLL sets the width from the replay's version (the clip's `version=` key,
filled in automatically by the finders from `Replays.info`): 30 bits for ≤ 412, 64 bits otherwise. It
patches the immediate of the `mov` above (so a later re-switch uses it) and writes the live field via the
global `ReplayFormatSettings*` at `0x1087980`. The setting is global and the game only re-applies it when
the format version changes, so it is set for every replay. Verified: a 2021 replay and a 2026 replay
exported in one game session, no bitstream errors, correct players and kill feed.

```text
python -m nautsexport find multikills --character ayla -o clips.json    # includes 4.7.2 replays
python -m nautsexport export clips.json
```

## Caveats

* Some sounds of 4.7.2 replays render as noise in the current game; the exporter silences them
  ([Sound](HOW_IT_WORKS.md#sound)).
* Replays on Steam Workshop maps (`mapModId` ≠ 0 in `Replays.info`, e.g. the brawl map *brawlEscort*) make
  the game wait forever for a download; `iter_replays()` skips them.
* **3.2.8 (version 317) replays** play too: they use an older format (chunk format 27, `Replay_<from>_<to>
  .blockData` / `.continuousData` files instead of `.b` / `.c`), which build 423 still reads, with 30-bit player
  ids like 412. They have no `replayID`, so the exporter makes a copy with one first
  ([USAGE](USAGE.md#replays-without-a-replay-id-328)). Tested on 11 replays from June 2024 and January 2025.
* Even older versions: build 423 ships `Data\Versions` files for every version from 144 on, so they may play
  the same way, but none were available to test; `find` only lists 317, 412 and 414–423.

## Converting the files instead (research tools)

[`re/replay412/`](../re/replay412/README.md) contains a converter that rewrites 412 replays into the 64-bit layout so the *unmodified*
game can play them (`convert_replay.py`; it needs the bit positions of the id fields, extracted by running
the game's own chunk parser in a game instance: `extract_offsets.py` + `frida/extract.js`), and
`nauthash.py`, which reproduces the `Replays.info` summary hash (SHA-1 of the printed `<Replay>` element +
profile id, shuffled by a multiply-with-carry generator). The exporter doesn't need them; they are kept for
reference and for playing old replays in the unmodified game.
