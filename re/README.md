# Reverse-engineering toolkit

Scripts used to find the game functions the exporter calls; the story is in
[docs/REVERSE_ENGINEERING.md](../docs/REVERSE_ENGINEERING.md). Needs `pip install pefile capstone frida`.

Work on a *copy* of the game exe and set `NAUTS_EXE` to it (e.g. `<workspace>\bin\Awesomenauts_423.exe`);
`NAUTS_RE` is the workspace folder for `ghidra\dump.ps1`. Some scripts still contain the original workspace
paths; adjust them.

| script | |
|---|---|
| `tools/strref.py <regex>` | ASCII strings matching a regex and the functions referencing them |
| `tools/xref.py <text> ...` | code references to exact strings |
| `tools/absref.py <hexaddr> ...` | code referencing an absolute address (e.g. a global) |
| `tools/calls.py <hexaddr> ...` | direct `call` sites of a function |
| `tools/vt.py <hexaddr> ...` | vtables containing a method, and the code that installs them (constructors) |
| `tools/nautdis.py <hexaddr> <bytes>` | disassemble with string annotations |
| `tools/mdmp.py <file.mdmp>` | exception, registers and stack of a game crash dump |
| `ghidra/DumpAnchors.py` | Ghidra headless script: decompile every function referencing replay/encoder strings (+ callers) |
| `ghidra/DumpFuncs.py`, `ghidra/dump.ps1 <hex>...` | decompile chosen functions into `fn\<entry>.c` |
| `frida/run_trace.py <script.js> [seconds] [log]` | attach Frida to the running game and log messages |
| `frida/run_query.py <script.js> <type> <json>` | attach, post one message, print the reply |
| `frida/trace_export.js`, `trace_load.js` | log calls of the replay/encoder functions with arguments and call stacks |
| `frida/slot_map.js`, `widget_names.js` | map hotkey slots to players, find the name inside a portrait widget |
| `frida/find_from.js`, `peek.js` | pointer-path search from a global; quick memory peeks |
| [`replay412/`](replay412/README.md) | research tools for 4.7.2 replays |

Ghidra setup used: Ghidra 11.0.3 (runs on Java 17), `support\analyzeHeadless.bat` with `MAXMEM=8G`:

```text
analyzeHeadless <workspace>\proj nauts -import Awesomenauts_423.exe -analysisTimeoutPerFile 7200
analyzeHeadless <workspace>\proj nauts -process Awesomenauts_423.exe -noanalysis -readOnly ^
    -scriptPath re\ghidra -postScript DumpAnchors.py <workspace>\out
```

Frida can't attach once the 32-bit game has about 1.8 GB in use; attach early, or use the DLL's logging.
