# Modifying the exporter

## Code tour

```text
exporter/nauts_export.c   the DLL (one C file)
  EXPORT forwarders       #pragma comment(linker, "/export:...") -> xinput1_3_orig.dll
  enum A_*                game addresses (VAs at the exe's preferred base 0x400000; VA() adds the ASLR delta)
  EXPECT[]                first bytes of each used function = build check
  load_job()              job-file parser (settings + clip lines with key=value overrides)
  hook5()/hookN()         jmp hooks on function prologues; patch_bytes() for other in-memory patches
  frame_detour            per-frame callback on the game-logic thread (saves the SSE registers, see below)
  on_frame()              the job state machine:
                            WAIT_MENU -> (OFFLINE_WAIT -> OFFLINE -> OFFLINE_SETTLE) -> LOAD -> WAIT_HUD
                            -> SETTLE -> FOLLOW (-> REFOLLOW -> FOLLOW) -> (FRAME) -> EXPORT -> WAIT_ENC -> NEXT
                            -> DONE -> QUIT, or in server mode DONE -> IDLE (polls the queue folder)
  start_export()          builds the export options + applier and calls applyOptions
  frame_step()/frame_box() camera=frame measurements and the fitted camera
  convert_samples()       the sound limiter; sanitize_sources() silences broken sounds
  mute thread             Core Audio per-app mute, unmute on exit / after a crash
nautsexport/replays.py    Replays.info / Chatlog.info parsing, character and map names
nautsexport/events.py     kills, deaths, multikills, announcements from the kill feed
nautsexport/finders.py    clip builders (multikills, kills/deaths, overview stills, full match, close calls)
nautsexport/jobs.py       job files, parallel workers, result collection, ffmpeg conversion
nautsexport/splits.py     matches recorded as two replays (disconnect + rejoin): find and merge them
nautsexport/nauthash.py   the Replays.info summary hash (copy of re/replay412/nauthash.py)
nautsexport/server.py     export servers: start/stop/status, queue folders
nautsexport/game.py       game folder, DLL install, ffmpeg management
nautsexport/cli.py        argparse front end
nautsexport/blocks.py     reference decoder for main blocks and companions
nautsexport/highlights.py counter timeline, native index bindings and lazy player tracks
nautsexport/combat.py     exact kill events, ability evidence, damage and HP estimates
nautsexport/scoreboard.py persistent player counters, K/D and base result
exporter/replay_index.c   optional 64-bit track index for offline analysis
analysis/closecall/       CLI, per-replay caches and recorded resource names

gui/                      tkinter app (see gui/README.md)
installer/build_app.py    PyInstaller build of the one-file app
```

Build after any change to the C file: `exporter\build.bat`, then `python -m nautsexport install` (the
`export` command also re-installs the DLL when it changed).

## Game addresses (build 423)

All addresses are virtual addresses for image base `0x400000` (the exe is ASLR-relocated at run time).

| address | what | notes |
|---|---|---|
| `0x94fe80` | per-frame update of the game-logic thread | called from the loop in `0x950fd0`; **gets a float in xmm1** |
| `0x7e4fc0` | replay HUD setup (`this` = HUD) | HUD+0x54 export dock, HUD+0x5c toolbar |
| `0x5610b0` | replay browser: search and watch | `thiscall(browser, std::string matchId, bool online)`, `ret 0x1c` |
| `0x55e720` | `ReplaysFromDiskContainer::reloadReplaysFromDisk` | ecx = browser+0x64, float in xmm1 (`[0xf7498c]`) |
| `0x10878e4` | global: menu manager | +0xec = replay browser |
| `0x4ef490` | match-ID parser | base-30 alphabet, trailing `0` |
| `0x80d7f0` | toolbar: select player (hotkeys 1–6) | `thiscall(toolbar, int slot)`; widgets at toolbar+100, info at widget+0x1c, name (wstring) at info+0x68 |
| `0x813d60` | `ReplayVideoEncoderOptionsApplier::applyOptions` | `thiscall(applier*, options*)` |
| `0x810050` | export dock button handler | builds the applier: dock+4, +0xc, +8, +0x14, +0x10 |
| `0x810a50` | builds the options struct from the dock widgets | layout below |
| `0x8142c0` / `0x814350` | getStartTime / getEndTime | start = min×60 + sec |
| `0x8143d0` | applies the camera choice | case 3 follow current, case 4 free camera |
| `0x7c1d80` / `0x7c1ce0` | camera director: follow player / free camera | director = applier[1] |
| `0x788850` | camera clamp | map settings = `*(*(*(*(director+0x14)+0x1c)+0x30)+0x34)`, boundaries at +0x214.. |
| `0x814850` | "Video recording finished" popup | patched to `ret 4` |
| `0xa9eb80` | `SaveGameManager::save` | patched to `ret` in export mode |
| `0x8630a0` | single-instance check | `OpenMutexW("Awesomenauts")` |
| `0x8bc4a0` / `0x8ba440` | `VideoEncoderThreadManager` / `VideoEncoder` constructors | ffmpeg command lines are built here |
| `0x815d90` | codec → command-line flags | reads `customCommand.txt` for codec 6 |
| `0x815df7` | `push 0xf30330` (x264-high flags) | operand rewritten by the `encoder` directive |
| `0x7d98f0` | `mov dword [esi+0x38], 0x40` (player-id width in replay chunks) | immediate patched to 0x1e for version-412 replays |
| `0x1087980` | global `ReplayFormatSettings*` | +0x00 format version, +0x38 player-id width, +0x9b4 initialised |
| `0x709810` | recording mixer: sums the per-sound float buffers (thiscall, ecx = vector of 0x20-byte entries: +0 float *stereo, +4 type, +8 frames; edx = frames) | hooked (6 bytes) to silence buffers with NaN/absurd values (broken sounds of old replays); per-sound rendering is `0x70a210`, mono->stereo `0x7098f0` |
| `0x70a4f0` | recording mixer: float -> int16 loop (`cvttss2si ecx,[ebx+edx*4]; mov [edi+edx*2],cx; inc edx; cmp edx,esi; jl`) | replaced by a jmp to the DLL's peak limiter (`fix_audio`); the loop continues at `0x70a4fe`. The PCM goes from the sound manager (`0x1087c08`, vtable `0xf46110`, `+0x14` = take the next buffer) to the encoder's audio ffmpeg via `fwrite` (`0x8bc870`) |
| `0x7dcb7b` | `call 0x6b58b0` in the world-animation visualiser `0x7dc990` (record in ebx: +0x0c/+0x1c start/end, +0x20 template, +0x4c position track, +0x5c angle track; esi = visual, +0x18 sprite: +0x10 angle, +0x44 mirrored) | redirected to the DLL's angle fix (`fix_angles`) |
| `0x6b58b0` / `0x6b59e0` | float / position track lookup | thiscall(track, out*), time in xmm2, `ret 4`; returns out |
| `0x7d9800` | `ReplayFormatSettings` setup | angle groups (min 0, max 360, 7 bits) at +0x14c, +0x1e8, +0x340 |
| `0xb3f0a0` | `BitOutStream` write of a scaled float | converts to unsigned and caps at 2^bits-1: negative angles are lost |
| `0x8096c0` | time dock button handler | rewind/forward write `*(timeDock+8)+0x34` (replay clock, seconds) = clock ∓ 15 / 3 s; the DLL seeks by writing that float (camera=frame) |
| `0x8098f0` | `ReplayTimeControlDock::setPaused(bool)` | thiscall, `ret 4`; state in timeDock+0x10 (1 = paused) |
| `0x8099a0` | `ReplayTimeControlDock::setPlaybackSpeed` | ecx = time dock (applier[3]), speed in xmm1; accepts 2^n for log2(8·speed) in 0..6 |
| `0x8baec0` | `VideoEncoder::isX264EncoderAvailable` | runs `ffmpeg-gpl\ffmpeg -version` |
| `0x60bc40` | menu action `Switch_To_Offline` (0x0e, the "Play offline" button) | thiscall, **two ignored stack args, `ret 8`**; calls network object vtable slot 9 = set +0x2d |
| `0x1087c68` | global: network manager | `*(*(mgr+8)+0x24)+0x84` = Steam network object (vtable `0xf0a274`): +0x2c servers connected (Steam callback 101), +0x2d offline flag (left uninitialised), +0x40 auth state |
| `0x10879e0` | global: `SteamManager*` | +8 = `SteamAPI_Init()` succeeded (`0x88d2a0`) |
| `0x60c980` | computes the "Network" menu variables each frame | struct = `*(menu manager+0xe0)` (ctor `0x60c8f0`); names/offsets registered in `0x60cc80`: +0x14 isConnectedToCloud, +0x16 isConnectingToCloud, +0x18 offlineModeEnabled, +0x1a isSignedInOffline, +0x1b isWaitingForSteamAuthentication, +0x2c isInQueue, +0x2d hasInitialUserdata, +0x2e hasUserId |
| `0x5273a0` | Steam callback 101 (servers connected): `mov byte [ecx+0x2c], 1; ret 4` | `-nautsnoservers` patches the 1 to 0 |
| `0x527138` | `mov eax, 1` after `SteamUser()->BLoggedOn()` → network object +0x2c at start-up | `-nautsnoservers` patches the 1 to 0 |
| `0x1087c34` | global: localization manager | `0x94c2b0` = lookup, thiscall(out `std::wstring*`, key `std::wstring*`, 0); keys `NameChar<Class>` / `NameChar<Class>_Short` give the character names (read once with Frida, stored in `nautsexport/replays.py`) |
| `0x60cc4c` | `mov byte [esi+0x2e], 0` | Network.hasUserId = false (no Steam user id); patching the immediate to 1 enables the greyed-out "Play offline" button |
| `0x6da7b0` | menu action entry: `execute(ctx, instance)` | thiscall, `ret 8`; entry vtable `0xf201c4`: +0x18 id, +0x1c parent node, +0x38 action type (`0x6969c0` = names), +0x3c action object (its vt[2](ctx, instance) does the work). Hooked (7 stolen bytes) to learn ctx/instance per menu tree |
| `0xf1b0f0` / `0xf205e0` / `0xf140bc` | menu tree root / if-node / event-handler block vtables | nodes: +0x18 id, +0x1c parent, +0x20/+0x24 child vector (12-byte elements, node at +8); event handlers are not in the child vectors |
| (data) | `Assign_Variable main.connectingAtStart = false` | Assign action object: variable name std::string at +0xc, value ("false") std::string at +0x58; the DLL runs this entry to close the connection popup |

Export options struct (0x58 bytes, `ExportOptions` in the C file):

| offset | field |
|---|---|
| 0x00 | `std::string` frame rate text, e.g. `"60 fps"` (split on space) |
| 0x18 | `std::string` resolution text, e.g. `"1920x1080"` (split on `x`) |
| 0x30 | camera: 0 auto, 1 auto red, 2 auto blue, 3 current character, 4 current position |
| 0x34 / 0x38 / 0x3c | start type (0 beginning, 1 current, 2 specific), minutes, seconds (floats) |
| 0x40 / 0x44 / 0x48 | end type (0 end, 1 duration, 2 specific), minutes, seconds (floats) |
| 0x4c | codec (0–4, 6) |
| 0x50..0x57 | minimap, chat, topbar, gameplay messages, bought items, skill dock, music, sound |

Camera director (applier[1]): +0x24 active controller, +0x28 camera object (x at +4, y at +8, zoom at
+0x20), +0x30 default zoom, +0x40 mode (0 auto, 2 follow, 3 free).

## Pitfalls

* **SSE registers**: the per-frame function takes a float in `xmm1`. A hook that doesn't preserve
  xmm0–xmm7 causes an integer divide-by-zero a few frames later.
* **Hidden arguments**: `searchAndWatch` reads a bool after the by-value string (`ret 0x1c`); without it
  the game takes the online path and calls a null pointer.
* **Timing**: menus exist before they are usable — wait ~12 s after the browser object appears.
* **Wrong thread**: game objects must only be touched from the game-logic thread (the frame hook), not
  from the DLL's own thread or the window thread.
* **The camera does not follow the recording player** by default; always select the player.
* **Popups get recorded**: anything the game shows during an export ends up in the video.

## Adding a feature

* New per-clip option → add a field to `Clip` in the C file, parse it in `apply_setting()`, use it in
  `start_export()` or the state machine, add it to `job_text()` / `Clip` in `jobs.py` and to the CLI.
* New finder → a function in `finders.py` that returns `Clip`s (see `kill_clips`).
* Reading more game state → see [REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md) for the toolkit; add a
  log line first (the `probe 1` job directive logs camera values), then use it.

## Porting to another game build

1. Analyse that exe with Ghidra (`re/ghidra`, see REVERSE_ENGINEERING.md).
2. Find every address in the table again — the log strings are the same in all builds, so
   `re/tools/strref.py "ReplayViewer constructor"` etc. lead straight to the functions.
3. Check struct offsets (options struct, HUD/dock/toolbar fields, director, name path).
4. Put the new addresses in a second table, select the table by checking `EXPECT[]` bytes per build.
