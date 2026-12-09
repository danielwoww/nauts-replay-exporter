# How it works

## Replays are not videos

A replay is a folder in `<game>\Data\Replays\Replay_YYYY_MM_DD_HH_MM_SS\`:

| file | content |
|---|---|
| `Replays.info` | XML: map, game version, duration, `replayID`, and every player (name, class, skin, team, local?, bot?, joined/left times) |
| `Chatlog.info` | XML: the kill feed, announcements and chat, each with `time` = whole seconds since the replay started |
| `<steamid>_<from>_<to>.b` / `.c` | the recorded match in 10-second blocks, bit-packed (the `_w` suffix marks the last block of a recording: the match end, or a disconnect - see [repair-splits](USAGE.md#matches-recorded-as-two-replays)) |
| `Data\Replays\Replays.info` | an index of all replays, used by the replay browser |

There are no pictures in a replay. To make a video, the game has to load the map and play the match back
from the recorded data, exactly like the replay viewer does. That is why this tool drives the game instead
of decoding replays itself. The kill feed in `Chatlog.info` is enough to find most moments without the game;
close calls need the recorded health and damage data ([analysis/closecall](../analysis/closecall/README.md)).

Normally only the game build that recorded a replay can play it back (`version` in `Replays.info`). Build
423 plays the earlier 5.0 builds (414–422; it ships their data in `Data\Versions`), and with the exporter's
help also 4.7.2 (version 412) and 3.2.8 (version 317) replays: see [OLD_REPLAYS.md](OLD_REPLAYS.md).

## The in-game encoder

The replay viewer has a video export panel (*Export replay to video file*): camera, start time, end time,
frame rate, resolution, encoder, and eight checkboxes. When you press *Export video*, the game:

1. builds an options struct from the panel and calls `ReplayVideoEncoderOptionsApplier::applyOptions`;
2. sets up the camera, hides parts of the HUD, jumps to the start time and starts a
   `VideoEncoderThreadManager` that renders every frame off-screen at the chosen resolution;
3. pipes the raw frames and the sound into ffmpeg ([FFMPEG.md](FFMPEG.md)):
   ```text
   ffmpeg_windows -r 60 -pix_fmt bgra -s 1920x1080 -f rawvideo -y -i -  <codec flags>  <name>-temp.mpeg
   ffmpeg_windows -y -f s16le -acodec pcm_s16le -ar 44100 -ac 2 -i - -f vob -ac 2 -ab 320K <name>-tempAudio.wav
   ffmpeg_windows -y -i <video> -i <audio> -map 0 -map 1 -vcodec copy -acodec copy <name>_0001.mpeg|.mp4
   ```
4. shows a "Video recording finished. Want to go to your video now?" popup.

Rendering a clip takes about as long as the clip itself.

## The exporter DLL

The game loads `xinput1_3.dll` from its own folder. The exporter *is* that DLL: it forwards the XInput
functions to the original (renamed to `xinput1_3_orig.dll`), and only when the command line contains
`-nautsjob <file>` or `-nautsserver <queue>` it:

1. **checks the game build** by comparing the first bytes of every function it uses. On any mismatch it
   switches itself off and writes `error wrong-game-build`.
2. **changes the game in memory** (never on disk):
   * a jump hook on the per-frame update of the game-logic thread, so the job runs one step per frame on the
     same thread as the game's own menu and replay code;
   * a hook on the replay HUD's setup, which leads to the toolbar, the export panel and the camera director;
   * the "recording finished" popup returns immediately (it would be filmed into the next clip);
   * `SDL_GetAppState` always reports "active", so the game keeps running when it isn't the foreground window;
   * `OpenMutexW("Awesomenauts")` reports "not found", so several instances can run;
   * `SaveGameManager::save` returns immediately, so export runs never write your save game;
   * ffmpeg is started without a console window (`CREATE_NO_WINDOW`).
3. **runs the job**, clip by clip:
   * waits until the main menu is ready and reloads the replay list from disk;
   * calls the replay browser's *search and watch* function with the replay's **match ID**: the `replayID`
     written in base 30 with the alphabet `0123456789BCFGHJKLMNPQRSTVWXYZ` plus a trailing `0` (the code the
     game's Watch screen shows);
   * waits for the replay HUD, reads the player names from the top-bar portraits and selects the requested
     player, like hotkeys 1–6 do (the replay camera does **not** follow the recording player by default);
   * for fixed cameras, writes the camera position and zoom ([below](#cameras));
   * fills the export options struct and calls `applyOptions` directly;
   * waits until the video is finished and writes `done <id> <file>` to `<job>.result`;
   * clips of the same replay reuse the loaded replay.
4. **quits the game** after the last clip. In server mode it archives the job (`*.job.done`) instead and
   waits for the next one in its queue folder, until a `quit` file appears.

The Python side (`nautsexport.jobs`) writes the job files, starts the game at below-normal priority,
watches the `.result` files, moves (and if needed converts) each finished video, and writes
`results_*.json`.

### Game window

The game creates its window with SDL 1.2's `SDL_SetVideoMode`, using the size from `Config.txt`. With
`-nautswindow WxH` the DLL changes the size on the way in (`Config.txt` isn't touched), and `-nautshidden`
hides the window once it exists. The encoder renders off-screen at the export resolution, so the window's
size doesn't change the videos. The close-call reader uses `-nautscorner` instead of a hidden window: a
small window in the screen corner, behind all other windows, because a hidden or off-screen window made
reading replays about 7× slower.

### Steam and offline mode

Without a Steam login the game shows an "Establishing connection... Connecting to Steam" popup on top of
everything, and the encoder would record it. The game's own **Play offline** button runs a menu-script
action that sets the variable `main.connectingAtStart` to false, which closes the popup. When
`SteamAPI_Init` failed, the DLL finds that same action in the main menu and runs it on the game thread once
the menu is up. With Steam logged in nothing happens.

When Steam is running but can't reach its servers, the game never becomes "connected" and the popup stays
too. The DLL checks the game's `Network.isConnectedToCloud` menu variable when the menu is ready; if it isn't
connected, it waits up to `offline_wait` seconds (default 20) and then closes the popup the same way.

Every finished video is still checked for the popup (two full-width teal lines at 43 % and 57 % of the
height). Affected clips get `"status": "dialog"` in `results_*.json`. `offline 0` in the job file (or
`-nautsnooffline`) switches this off, and `NAUTS_REQUIRE_STEAM=1` makes `export` refuse to run without Steam.

### Sound

The game renders the video's sound itself: for every video frame it mixes the sounds in floating point and
pipes 16-bit PCM to ffmpeg. The exporter fixes two problems in that mixer.

* **Clipping.** The game converts the float mix to 16 bits without clamping, so loud moments (explosions)
  wrap around from full positive to full negative, which sounds like harsh crackling. This happens in the
  game's own exports too. The DLL replaces that conversion loop with a smooth stereo limiter: the mix is
  first lowered to 70 % (`audio_gain 0.7`; the game mixes very loud), and peaks above 30,000 are turned down
  within about half a millisecond and released over 80 ms. `fix_audio 0` restores the game's conversion.
* **Broken sounds in old replays.** In 4.7.2 replays some sounds render garbage (NaN and values up to 1e38,
  in bursts), which made a loud noise wall. Before the mixer adds up the per-sound buffers, the DLL silences
  any buffer with invalid values for that frame. The job log counts them ("broken sound frames silenced");
  newer replays have none.

For checking, the job directive `dumpaudio <folder>` writes the raw PCM to that folder.

**Muting** (`mute 1`, `-nautsmute`): because the game renders the sound itself, what the speakers play
doesn't matter for the video. The DLL mutes the game's audio session on every playback device (the per-app
switch in the Windows volume mixer). Windows remembers that setting, so the DLL unmutes when it exits; for an
instance that crashed or was killed it leaves a marker (`%LOCALAPPDATA%\nautsexport\muted_<pid>.flag`), and
the next start of the game, exporting or not, unmutes it.

### Projectile angles

![Clunk's missile, aimed down: level in the game's replay (top), along its trail with the fix (bottom)](screenshots/projectile_angles_clunk.jpg)

Replays store the angle of world animations (bullets, rockets, turret shots) as 0..360 degrees in 7 bits
(`ReplayFormatSettings`, the group at +0x14c), but the game's sprite angles run from -180 to 180. The recorder
converts the scaled value to an unsigned number and caps it, so every negative angle, which is any shot aimed
downwards with an unmirrored sprite, is saved as 0 and plays back level. This is in the game's own replay viewer
too, and the real angle isn't in the file. The positions are, so the DLL hooks the angle lookup of the
world-animation visualiser (`0x7dcb7b`, a call of the track lookup `0x6b58b0`) and, for a level angle, takes
the direction of movement instead (sprite angle `atan2(dy, dx)`; mirrored sprites, which are stored as
`-atan2(dy, -dx)`, were never clamped and are left alone). It only does that for:

* animation templates the replay shows rotating: at least 3 samples, and 80 %, of their non-level angles follow
  their movement (the DLL scans every record of a replay block once, so the first shots of a clip are fixed too);
* records that are level for their whole life (at most 2.5 s) while flying in a straight line at constant speed:
  bullets of kinds that are only ever fired downwards (turrets mounted high). Falling or rising things speed up
  or curve, and slow-drifting effects live longer, so they keep their angle.

`fix_angles 0` turns it off; `angle_log 1` logs every decision and `angle_force <template>` draws a template at
90 degrees, to find out which animation it is.

### Playback speed and encoder flags

* **`speed`**: `applyOptions` resets the playback speed to 1×, so the DLL sets the wanted speed right after
  it. The encoder renders a fixed number of frames per second of *video*, so 0.5× gives a slow-motion clip
  twice as long (tested: a 6-second window at 0.5× gave a 12.05-second video, with sound). The viewer only accepts powers of two (0.125–8).
* **`encoder <flags>`**: the function that turns the codec choice into ffmpeg flags pushes the address of
  the *x264 high* flag string. The DLL points that instruction at its own string, so *x264 high* runs for
  example `h264_nvenc`, and the game writes an MP4 encoded on the GPU.

## Cameras

The export panel's *Current position* camera keeps the camera where it is but resets its zoom. The exporter
writes the wanted centre into the camera object and the wanted zoom into the default it is reset from, right
before calling `applyOptions`. The visible width in world units equals the zoom value; the view is clamped
into the map's camera boundaries (read from the map settings), and the narrowest view is max(1.96, map height
× 16/9). `overview` centres on the boundaries and picks the width that shows the whole map.

### `camera=frame`

`frame` measures where the players are before it records:

1. For each kill in the clip it jumps the replay (by writing the replay clock) to just before the moment,
   lets the follow camera track one player and reads the camera position when the clock reaches the moment.
   Measured are the player 2 s before and at each kill, and each victim 1 s and 0.3 s before their death
   (for a death: the killer).
2. The follow camera trails the player a little and stops half a view from the map edges, so each reading
   counts as an area (0.35 units sideways, 0.25 down, 0.5 up; all the way to the edge when the camera was at
   its limit). A point more than 1.6 units from all others (a fall, a teleport) is dropped.
3. The clip is recorded with a fixed camera around those areas: width = margin (1.1) × their size, kept
   between 2.4 and 3.2 units (the follow view is 1.96). If the fight doesn't fit, the camera centres on where
   most points are. With `frame_size` the width is fixed and only the location is measured.

Measuring costs about 1 second per point (about 8 s for a double kill), plus a reload of the replay
([clean start](#clean-start)). In a test on 10 double and triple kills spread over all six maps, 8 were
framed well, 1 had the action at the edge, and 1 (a spread-out fight with a player dropping far down) was
mostly missed. Positions are accurate to about half a unit, and a fixed camera can't follow a fight that
moves.

### Clean start

The big centre-screen messages ("X has killed Y!", "Double Kill") remember the game time they appeared at.
After the replay jumps *back*, they stay on screen until the replay passes that time again. So a clip that
starts after the replay already played further (after `frame` measurements, or when an earlier clip of the
same match ends after this one starts) would show kill messages from its own future. With *gameplay
messages* on, the exporter therefore loads the replay again in that case (about 5 s). Jumps forward are
harmless. `clean_start 0` (`--no-clean-start`) switches this off.

## Parallel exports

Each worker is a separate game process with its own job file. The Python runner gives every worker whole
replays, because the game numbers its output files `<replay>_0001`, `_0002`, … per replay. Two workers gave
about 1.7× the throughput of one on an RTX 2070 with an 8-core CPU; each instance needs about 1.8 GB RAM.
