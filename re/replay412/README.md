# Version-412 replay tools (research)

See [docs/OLD_REPLAYS.md](../../docs/OLD_REPLAYS.md). The exporter does not need these (it switches the player-id width in memory);
they convert 412 replays so the *unmodified* current game can play them, and document how that was found.

| file | |
|---|---|
| `convert_replay.py` | rewrites a 412 replay's `.b` chunks with 64-bit player ids (`--replay-id`, `--batch`; see its docstring) |
| `extract_offsets.py`, `frida/extract.js`, `frida/attach_new.py` | find the id-field bit positions by running the game's chunk parser (needs a game instance) |
| `nauthash.py` | the `Replays.info` summary hash |
| `fndiff.py`, `treediff.py` | instruction-level diff of a function (tree) between two builds |
| `frida/width_hook.js` | force width 30 at the two read sites in a running game (what proved the theory) |

Paths in these scripts point at the original workspace (copies of both game exes); adjust them.
