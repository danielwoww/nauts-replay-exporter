# How it works

## Replays are not videos

A replay is a folder in `<game>\Data\Replays\Replay_YYYY_MM_DD_HH_MM_SS\`:

| file | content |
|---|---|
| `Replays.info` | XML: map, game version, duration, `replayID`, and every player (name, class, skin, team, local?, bot?, joined/left times) |
| `Chatlog.info` | XML: the kill feed, announcements and chat, each with `time` = whole seconds since the replay started |
| `<steamid>_<from>_<to>.b` / `.c` | the recorded *game simulation* in 10-second blocks (bit-packed; the `_w` suffix marks the block where the match was won) |
| `Data\Replays\Replays.info` | an index of all replays, used by the replay browser |

There are no pictures in a replay. To make a video, the game has to load the map and re-run the match
from the recorded data, exactly like the replay viewer does. That is why this tool drives the game instead
of decoding replays itself.

Normally only the game build that recorded a replay can play it back (`version` in `Replays.info`). Build
423 plays the earlier 5.0 builds (414–422; it ships old data versions in `Data\Versions`), and with the
exporter's player-id width switch also 4.7.2 / version 412 replays — see [OLD_REPLAYS.md](OLD_REPLAYS.md).

## The in-game encoder

The replay viewer's toolbar has a video export dock ("Export replay to video file"): camera, start time,
end time, frame rate, resolution, encoder, and eight checkboxes. When you press *Export video* the game:

1. builds an options struct from the widgets and calls `ReplayVideoEncoderOptionsApplier::applyOptions`;
2. sets up the camera, hides HUD parts, seeks the replay (by re-simulating from the start) and starts a
   `VideoEncoderThreadManager` that renders every frame off-screen at the chosen resolution;
3. pipes raw frames and audio into ffmpeg (see [FFMPEG.md](FFMPEG.md)):
   ```text
   ffmpeg_windows -r 60 -pix_fmt bgra -s 1920x1080 -f rawvideo -y -i -  <codec flags>  <name>-temp.mpeg
   ffmpeg_windows -y -f s16le -acodec pcm_s16le -ar 44100 -ac 2 -i - -f vob -ac 2 -ab 320K <name>-tempAudio.wav
   ffmpeg_windows -y -i <video> -i <audio> -map 0 -map 1 -vcodec copy -acodec copy <name>_0001.mpeg|.mp4
   ```
4. shows a "Video recording finished. Want to go to your video now?" popup.

Rendering is faster than real time; a 15-second clip near the start of a match takes ~15 s, later clips
take longer because seeking re-simulates the match from the beginning.

## What the exporter DLL does

The game loads `xinput1_3.dll` from its own folder. The exporter *is* that DLL: it forwards the XInput
functions to the original (renamed `xinput1_3_orig.dll`) and, if the command line contains
`-nautsjob <file>`, it:

1. **checks the game build** by comparing the first bytes of every function it uses; any mismatch → it
   disables itself and writes `error wrong-game-build`;
2. **patches the game in memory** (never on disk):
   * a 5-byte jump hook on the per-frame update function of the game-logic thread → the job runs one
     step per frame, on the same thread as the game's own menu and replay code;
   * a hook on the replay HUD's setup → it learns the HUD object, which leads to the toolbar, the
     export dock and the camera director;
   * the "recording finished" popup function → returns immediately (it would be filmed into the next clip);
   * `SDL_GetAppState` → always "active", so the game keeps running when it is not the foreground window;
   * `OpenMutexW("Awesomenauts")` → "not found", so several instances can run;
   * `SaveGameManager::save` → returns immediately, so export runs never write your save game;
3. **runs the job**, per clip:
   * waits until the main menu exists, reloads the replay list from disk;
   * calls the replay browser's *search and watch* function with the replay's **match ID** — the
     replayID written in base 30 with the alphabet `0123456789BCFGHJKLMNPQRSTVWXYZ` plus a trailing `0`
     (that is the code the Watch screen shows, e.g. `65X4T4G9V40T0`);
   * waits for the replay HUD, reads the player names from the top-bar portraits and calls the
     toolbar's *select player* function (what hotkeys 1–6 do) for the requested player — the replay
     camera does **not** follow the recording player by default;
   * for fixed cameras, writes the camera position and zoom (see below);
   * fills the 0x58-byte export options struct and calls `applyOptions` directly;
   * waits until the new video file appears in `Data\ReplayEncoder` and the temp files are gone, writes
     `done <id> <file>` to `<job>.result`;
   * clips from the same replay reuse the loaded replay; another replay is loaded straight from the
     replay viewer;
4. **quits the game** (`ExitProcess`) after the last clip — or, in server mode (`-nautsserver <queue>`),
   archives the job (`*.job.done`), goes back to polling the queue folder and only quits on a `quit` file.

Window and connection:
* **`-nautswindow WxH` / `-nautshidden`** — the game creates its window with SDL 1.2's `SDL_SetVideoMode`
  using the `Config.txt` values; the DLL hooks that import and changes the size/flags on the way in (no
  `Config.txt` edit), and hides the window once it exists. The encoder renders off-screen at the export
  resolution, so window size and visibility don't affect the videos (tested: hidden window, 1080p output).
* **Steam / connection screen (offline mode)** — without a Steam login the game shows an "Establishing
  connection... Connecting to Steam" popup on top of everything, which the encoder would record. The popup
  belongs to the data-driven "main" menu and stays while the menu-script variable `main.connectingAtStart`
  is true. The game's own "Play offline" button (enabled only when `Network.hasUserId`) leads to the main
  menu's handler `if (main.connectingAtStart) { on "skip": Assign_Variable main.connectingAtStart = false }`.
  When `SteamAPI_Init` failed (SteamManager `0x10879e0`+8 is 0), the DLL runs that same action entry once the
  menu is up: it hooks the menu's action-entry execute method (`0x6da7b0`) to learn each menu tree's running
  instance (ctx/instance), finds the `Assign_Variable main.connectingAtStart = "false"` entry in the entry
  pool next to an executed entry of the main menu tree, and calls `execute(ctx, instance)` on the game
  thread. With Steam logged in nothing happens. `offline 0` (job file) / `-nautsnooffline` turns it off.
  Every finished video is still checked for the popup (two full-width teal lines at 43 %/57 % height);
  affected clips get `"status": "dialog"`. `export` no longer needs Steam (`NAUTS_REQUIRE_STEAM=1` restores
  the old check).
* **Steam running but its servers unreachable** — `SteamAPI_Init` succeeds, but the game never gets
  connected and the popup stays. The game's "connected" state is the Steam network object's +0x2c, set at
  start-up from `SteamUser()->BLoggedOn()` (`0x527138`) and by Steam's "servers connected" callback (id 101,
  `0x5273a0`); the "Network" menu variable `isConnectedToCloud` (+0x14, computed by `0x60c980`) follows it.
  At "menu ready" the DLL checks that variable: not connected → it waits up to `offline_wait` seconds (default
  20) and then closes the popup the same way as without Steam. The game's own sockets aren't involved (it
  connects through the Steam client), so `-nautsnoservers` simulates the case by making both writes store 0.
  Tested: without the wait the popup was in 26/26 sampled frames, with it in 0/26 (job and server mode).
* **Sound fix (`fix_audio 1`, default)** — the replay recorder mixes the sound of each video frame itself in
  floating point and then converts it with `cvttss2si` + a 16-bit store (`0x70a4f0`), without clamping: loud
  moments (explosions) wrap around from full positive to full negative, which sounds like harsh crackling - in
  the game's own export too (measured: 423 wrap-arounds in 9 s of a fight). The DLL replaces that loop with a
  stereo peak limiter on the float values (instant gain reduction to stay at 31000, ~50 ms recovery): 0
  wrap-arounds, nothing at full scale. The raw PCM can be dumped with the job line `dumpaudio <folder>`.
* **Broken sounds in old replays** — in replays of game 4.7.2 (version 412) some sound sources render garbage
  (random floats up to 1e38 and NaN in bursts, ~11 % of a fight clip), a loud noise wall. Before the recorder
  adds the per-sound float buffers (`0x709810`), the DLL silences any buffer with NaN/infinite/absurd values for
  that frame (logged as "broken sound frames silenced"; new replays: 0).
* **No console windows** — the encoder starts ffmpeg with `CreateProcessA`; in export mode the DLL adds
  `CREATE_NO_WINDOW`, and the Python side starts its own helpers (ffmpeg, tasklist) the same way.
* **Mute (`mute 1` / `-nautsmute`)** — the game renders the video's sound itself and pipes the PCM to ffmpeg,
  so it doesn't depend on what the speakers play. The DLL mutes the process's audio session on every playback
  device (Core Audio `ISimpleAudioVolume::SetMute`, the per-app switch in the Windows volume mixer) from a
  separate thread. Windows remembers per-app volume, so the DLL unmutes when it exits; for crashed or killed
  instances it leaves a marker (`%LOCALAPPDATA%\nautsexport\muted_<pid>.flag`) and the next start of the
  game (exporting or not) unmutes. Tested: session muted on all devices during export, recorded audio level
  unchanged (-11.8 vs -11.9 dB mean), normal game start unmuted afterwards, also after a killed export.

Two more in-memory changes per job:
* **`encoder <flags>`** — the codec→flags function pushes the address of the x264-high flag string
  (`push 0xf30330` at `0x815df7`); the DLL rewrites that instruction's operand to point at its own string,
  so "x264 high" runs e.g. `h264_nvenc` and the game writes an `.mp4` encoded on the GPU.
* **`speed=`** — `applyOptions` resets the replay's playback speed to 1×; right after it returns the DLL
  calls `ReplayTimeControlDock::setPlaybackSpeed` with the wanted value. The encoder renders a fixed number
  of frames per second of *video*, so 0.5× gives a slow-motion clip twice as long (verified: a 6-second
  window at 0.5× → a 12.05-second video, audio intact). The viewer only accepts powers of two (0.125–8).

The Python side (`nautsexport.jobs`) writes the job file(s), starts the game (below-normal priority),
watches the `.result` files, moves and converts each finished video, and writes `results_*.json`.

### Fixed camera ("current position")

The export dock's *Current position* camera keeps the camera where it is but resets its zoom from a
default stored in the camera director. The exporter writes the wanted centre into the camera object and the
wanted zoom into that default right before calling `applyOptions`, then restores the default. Measured
behaviour: the visible width in world units equals the camera's zoom value (the game halves the default
it reads), the view is clamped into the map's camera boundaries (read from the map settings, see
`map_bounds()` in the DLL), and the minimum width is max(1.96, map height × 16/9). `camera=overview`
centres on the boundaries and picks the width that shows the whole map. `camera=frame` measures the
players first: it seeks the replay (by writing the replay clock) to 1 s before each (time, player) point,
lets the follow camera track that player until the clock reaches the point's time and reads the camera
position; the clip is then exported as a fixed camera around all points (details in USAGE.md).

### Parallel exports

Each worker is a separate game process with its own job file; the Python runner gives every worker whole
replays because the game names output files `<replay>_0001`, `_0002`, … per replay. Two workers gave
about 1.7× the throughput of one on an RTX 2070 / 8-core PC; each instance needs ~1.8 GB RAM.
