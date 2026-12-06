# Reverse-engineering toolkit

Scripts used to find the game functions the exporter calls. See ../docs/REVERSE_ENGINEERING.md for the story.
Set `NAUTS_EXE` to a *copy* of the game exe (e.g. `C:\dev\nauts-re\bin\Awesomenauts_423.exe`).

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

Ghidra setup used: Ghidra 11.0.3 (runs on Java 17), `support\analyzeHeadless.bat` with `MAXMEM=8G`:

```text
analyzeHeadless C:\dev\nauts-re\proj nauts -import Awesomenauts_423.exe -analysisTimeoutPerFile 7200
analyzeHeadless C:\dev\nauts-re\proj nauts -process Awesomenauts_423.exe -noanalysis -readOnly ^
    -scriptPath re\ghidra -postScript DumpAnchors.py C:\dev\nauts-re\out
```

Frida can't attach once the 32-bit game has ~1.8 GB in use; attach early or use DLL logging.
