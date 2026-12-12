# How the replay exporter was reverse engineered

This is the path from "the game has a replay-to-video button" to "a command-line exporter that calls the
game's own functions", including the dead ends. Addresses are for build 423 at image base `0x400000`.

## Tools

| tool | used for |
|---|---|
| Python + `pefile` + `capstone` (`re/tools`) | quick looks: strings, string cross-references, disassembly, vtables, call sites |
| Ghidra 11.0.3 headless (`re/ghidra`) | full auto-analysis (~15 min) and batch decompilation of chosen functions |
| Frida (`re/frida`) | hooking the running game: who calls what, with which arguments and call stacks |
| The game's own logs | `Application*.log` in the game folder log almost every subsystem, including the exact ffmpeg commands |
| Minidumps | the game writes `awesomenauts_423_crash_*.mdmp` on a crash; `re/tools/mdmp.py` prints the exception and registers |
| MSVC (32-bit) | building the proxy DLL |

## 1. Look at the data first

* `Data\Replays\Replay_*\` contains `.b/.c` bit-packed simulation blocks, `Replays.info` and
  `Chatlog.info`. No video, no images → the game must re-simulate to render, so the exporter has to run
  inside the game. (An old community parser, thomaswp/AwesomeReplays, decodes movement paths from the
  older `.blockData` format, which is not enough to render anything.)
* `Chatlog.info` holds the kill feed with times; comparing an exported video with the feed showed that
  feed time equals replay time (kill at 1:54 in the feed is at 1:54 in the replay).
* The local player's own multikills are not announced in the feed; other players' are. 1,700+ announced
  multikills gave the window: kills ≤ 5 s apart.
* Replays only play in the build that recorded them (old builds: see [OLD_REPLAYS.md](OLD_REPLAYS.md)).

## 2. Strings tell you where to look

The exe is a 32-bit MSVC program with almost all RTTI stripped, but it is full of log strings with class
and function names. A string-reference scan (`re/tools/strref.py`) immediately gave:

* the ffmpeg command fragments (`-vcodec mpeg1video -qscale 3 …`, `-f rawvideo -y -i -`, `-map 0 -map 1`),
  the folder names `ffmpeg-gpl\` / `ffmpeg-lgpl\`, `customCommand.txt`, `ffmpeg -version`, `--enable-libx264`;
* localisation keys for every export-dock option (`replay_encoder_camera_option_current_position`, …);
* `ReplayViewer constructor starts. Loading replay`, `VideoEncoder constructor starts`,
  `ReplayVideoEncoderOptionsApplier::applyOptions`, `VideoEncoderThreadManager …`.

Most strings are referenced from exactly one function, so each one pins down a function. Strings stored in
global `std::string`s are initialised by small static-initialiser stubs; follow the global's address
(`re/tools/absref.py`) instead of the string.

## 3. First automation: clicking (dead end, but useful)

The first version drove the replay viewer with synthetic mouse/keyboard input and pixel checks. It worked,
and it produced the most important discovery: **the clips followed the wrong player.** The replay camera
does not follow the recording player by default. Template-matching the ability icons above the health bar
caught it. Window messages posted to the game were ignored (SDL 1.2 / DirectInput), so the only way to
stop needing the real mouse was to get code into the process.

## 4. Getting code into the game

The game imports `XINPUT1_3.dll` by ordinal and ships its own copy in the game folder, which Windows loads
before the system one. A replacement DLL that forwards every export (`#pragma comment(linker,
"/export:XInputGetState=xinput1_3_orig.XInputGetState,@2")` …) to the renamed original is a clean,
reversible way in. It runs `DllMain` before the game's `main`, so it can patch imports and install hooks
early, and stays inert without its command-line switch.

## 5. Tracing the export with Frida

Hooks on the functions found via strings (`ReplayViewer` ctor `0x816090`, `VideoEncoder` ctor
`0x8ba440`, `openPipeStream` `0x8bb2f0`, finalisation `0x8bb4f0`) logged arguments and fuzzy call stacks
during one manual export. Findings:

* the replay viewer is created on a loader thread from a game "state" object;
* the encoder runs on its own `EncoderThread` and feeds ffmpeg `-pix_fmt bgra` raw frames;
* the export used `ffmpeg-lgpl` for MPEG-1 even with a full ffmpeg in `ffmpeg-gpl` — which led to the
  x264 check: it runs the literal command `ffmpeg -version` in `ffmpeg-gpl\`, so `ffmpeg.exe` must exist
  next to `ffmpeg_windows.exe`.

Frida limit: once the 32-bit game has ~1.8 GB in use, Frida can't allocate its agent anymore ("unable to
allocate target memory"); from then on the DLL's own logging was the instrument.

## 6. Ghidra: from the dock to `applyOptions`

Ghidra headless (`re/ghidra/DumpAnchors.py`) decompiled every function referencing replay/encoder
strings plus their callers; `DumpFuncs.py` decompiles any list of addresses on demand.

* `applyOptions` turned out to be `0x813d60` (the string-anchored `0x8145e0` was only its error branch).
  It takes an *applier* (5 pointers) and an *options* struct.
* Its only caller `0x810050` is the export dock's button callback (`"buttonRecord"`), which builds the
  applier from five dock fields and the options via `0x810a50` → the full 0x58-byte layout
  (two `std::string`s for fps and resolution, camera/start/end/codec ints, four floats, eight bools).
* `getStartTime`/`getEndTime` (`0x8142c0`/`0x814350`) gave the time encoding (minutes×60+seconds).

## 7. Loading a replay without the menu

* The Frida trace showed `ReplayFilesLister` being created with the replay's `replayID` — loading is by ID.
* The replay "state" class was found through its vtable (the state's method `0x7fd760` is a vtable slot;
  the vtable is written by the constructor `0x7fd380`), and its constructor's callers are the replay
  browser's watch functions: `0x562000` (start watching) and `0x5610b0` (*search and watch*).
* The menu's action dispatcher `0x4fa3b0` maps menu action IDs (`WatchSelectedReplay` = 0x5c,
  `SearchAndWatchReplay` = 0x5a, …) to those functions and shows how to get the browser:
  `*(*0x10878e4 + 0xec)`.
* First calls failed in instructive ways:
  * crash at EIP 0 → `searchAndWatch` ends with `ret 0x1c`: there is a bool argument after the 24-byte
    `std::string`; garbage there selected the online path;
  * "replay did not load", browser flag `badId` set → the function wants the **match ID** shown in the
    UI, not the replayID. The parser (`0x4ef490`) reveals it: base 30, alphabet
    `0123456789BCFGHJKLMNPQRSTVWXYZ`, look-alike letters normalised (O/D→0, I→1, E→3, A→4, U→V), most
    significant digit first, terminated by the alphabet's first character.

## 8. Running on the right thread at the right time

* The game logic, menus and replay viewer run on a pthread "game thread", not the window thread. The
  first frame hook (`0x950fd0`) fired once — it is the loop itself; its per-iteration call `0x94fe80` is
  the real per-frame function.
* That function receives a float in `xmm1`. The first hook saved only the general registers, and the C code clobbered
  xmm1 → integer divide by zero in `0x8483a0` a moment later (diagnosed from the game's minidump). The hook
  now saves xmm0–xmm7.
* The browser object exists before the menu is usable; calling too early was silently ignored. Waiting
  12 s after it appears is reliable.

## 9. Following the right player

The hotkeys 1–6 call `0x80d7f0(toolbar, slot)`. Finding which slot is which player: a breadth-first search
from each top-bar portrait widget for UTF-16 strings matching known names (`re/frida/widget_names.js`)
found the name at `widget+0x1c → +0x68` (an MSVC `std::wstring`). The toolbar is HUD+0x5c and the dock
HUD+0x54; the HUD comes from hooking its setup function `0x7e4fc0`, found as the common caller of the
toolbar and dock constructors (found via their vtables, whose first slots are the button callbacks).

## 10. Things that got filmed by accident

The "Video recording finished" popup of clip N appeared in clip N+1 (caught by the icon check). Its show
function `0x814850` is now patched to `ret 4`.

## 11. Fixed camera and the whole-map view

`applyOptions` case 4 ("current position") resets the camera zoom from director+0x30 and switches to the
free camera controller (`0x7893e0`), which only moves on mouse drags and clamps the view in `0x788850`. The
clamp revealed the map settings chain and the camera-boundary floats (+0x214…+0x230, the same names as the
level editor's `leftCameraBoundary` …). A `probe` job directive logged camera values while exporting test
clips at different zooms; the clamped positions showed that visible width == zoom and that the game halves
the default it reads. That is enough to compute an exact whole-map view.

## 12. Parallel instances

A second instance stopped at start-up: the log said "An instance of Awesomenauts is already running"; the
check is `OpenMutexW(L"Awesomenauts")` at `0x8630a0`. The DLL fakes "not found" in export mode. Because all
instances share one Steam Cloud save file, `SaveGameManager::save` (`0xa9eb80`, found via
`"SaveGameManager: Saving!"`) is disabled in export mode; the save file's hash was verified unchanged after
a parallel run.

## 13. Offline mode: the dead ends

Without Steam, the game's "Connecting to Steam" popup would be recorded into every video. What did **not**
work:

* there is no command-line or `Config.txt` switch for offline mode;
* the menu action `Switch_To_Offline` (`0x60bc40`, the *Play offline* button's action) doesn't close the
  popup. Calling it also crashed at first: it is `ret 8`, with two stack arguments it ignores;
* forcing the "Network" menu variables or the Steam network object's fields doesn't close it either;
* synthetic SDL input doesn't reach the menu;
* blocking the game's sockets doesn't simulate "Steam can't reach its servers": the game connects through the
  Steam client, so `-nautsnoservers` patches the two writes of the "connected" flag instead.

What works is running the menu script's own action entry, `Assign_Variable main.connectingAtStart = false`,
found by hooking the menu's action-entry `execute` (`0x6da7b0`) and searching the entry pool next to an
executed entry of the main menu ([HOW_IT_WORKS.md](HOW_IT_WORKS.md#steam-and-offline-mode)).

## 14. The crackling sound

Exports had harsh crackles in loud fights, the game's own exports too. Dumping the PCM showed values jumping
from +32767 to −32768: the float-to-16-bit loop (`0x70a4f0`, `cvttss2si` plus a 16-bit store) doesn't clamp.
Fixing the finished audio afterwards drifted, so the DLL replaces the loop itself. An old 4.7.2 replay then
still had a noise wall: dumping the float mix showed NaN and values up to 1e38 in some per-sound buffers,
which are now silenced before the mixer adds them up (`0x709810`).

## 15. Highlight timeline and exact finishers

In build 423 the highlight manager requests continuous data at `0x7e28cc`
via `0x5c5a90`. The loop at `0x7e3160` walks player entries. At `0x7e31b0`
it uses the counter at entry offset `+0x4c` (track 3) and `0x7bff50` to
locate counter changes. The manager then requests main blocks via `0x5c5840`
at `0x7e29d5` and `0x7e2e5f`. The viewer also calls this routine at
`0x816b45` and `0x816c2e`. Selection uses the time bounds at offsets
`+0x5c` and `+0x60` in `0x5c6280`.

The local and remote paths at `0x5c5dcb` and `0x5c6439` both enter the main
block decoder `0x7cced0` at the beginning of a bitstream. The event reader
`0x7cff00` runs at `0x7cd0cc` after variable-length tracks. Events are
followed by beams, so the file end provides no fixed event offset.

The offline timeline combines increases on tracks 3 and 4 (kills and deaths)
by persistent entry ID. In 7,332 local blocks it flagged 1,950 blocks, covering
all 1,887 blocks with known player kills. Only 340 of 2,300 kill times matched
either counter within 1 ms. The counters alone cannot identify the finisher.

For exact search, `exporter/replay_index.c` walks lengths and saves bit offsets.
`nautsexport/highlights.py` reads type-11 events using the reference Python
decoder, validates the tail and seeks to the relevant player tracks, including
those across adjacent blocks. Checking every block preserves kills even if
companions are incomplete. The index needs no game process or game DLL.

## Reusable recipe

1. Find a log string → its function (`strref.py`), or the global it initialises (`absref.py`).
2. Decompile it and its callers (`dump.ps1 <addr> …`).
3. For virtual methods, find the vtable (`vt.py <method>`) → constructor → creator.
4. Confirm live with a Frida hook (arguments + backtrace) — before the process gets too big.
5. Call it from the DLL on the game thread; log everything; read crash minidumps when it goes wrong.
