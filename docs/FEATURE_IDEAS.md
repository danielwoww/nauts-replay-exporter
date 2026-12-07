# Feature ideas

Roughly ordered by value / effort.

Done in v0.2: native NVENC output (`--quality nvenc`, default), slow motion / fast forward (`--speed`),
export servers (`server start`), condition-based waits and per-clip timing in `results_*.json`.

## Easy wins
1. ~~Native NVENC output~~ – done via the `encoder` directive (the in-game *custom* option hung in testing).
2. **Smaller files** – tune the conversion (`-cq 23`, `-preset p6`, optional HEVC/AV1) and add `--max-size`.
3. **Montage builder** – concatenate exported clips (with a short crossfade and optional music) into one video
   via ffmpeg, ordered by date, kill count or map.
4. **Clip naming templates** – `--name "{date}_{map}_{label}_{victims}"`.
5. **Resume & dedupe** – keep a database of exported clips (replay ID + start + settings hash) so repeated
   runs only export new moments; retry failed clips automatically.
6. **More finders** – killing sprees, shutdowns ("The Killing Spree of X has ended"), first blood by you,
   kills with low health, kills on a specific character, base/turret kills (needs more kill-feed parsing).

## Exporter (DLL) features
7. ~~Playback speed~~ – done (`--speed 0.125 … 8`). Next: speed *ramps* within a clip (normal → slow at
   the kill → normal) by changing the speed from the frame hook at chosen replay times.
8. **Kill-cam / highlight reel camera** – the game has `ReplayHighlightReelCameraController` and a kill-cam
   dock; expose them as cameras.
9. **Camera paths** – keyframed position/zoom over the clip (pan from the player to an overview), by updating
   the free camera from the frame hook during the export.
10. **Follow a character instead of a name** – read the class of each player in the HUD so clips can follow
    "Ayla" even if the name is unknown or changed.
11. **Per-clip HUD layout** – hide the chat but keep kill notifications, hide nameplates, clean "cinematic"
    mode (needs finding the remaining HUD toggles).
12. **Event detection** – partly done: replays contain recorded HP tracks and damage numbers for every
    player (analysis/closecall reads them). Next: move the extraction into the DLL as an "analyze" job mode
    (no Frida), add assists, positions, and ability rules for other characters.
13. **Death/kill positions for stills** – log the killer's/victim's world position at kill time and frame
    the fixed camera on the fight automatically (smart "position" camera).
14. **Truly hidden window** – start the game in a small window on a hidden desktop / off-screen; the encoder
    renders off-screen at full resolution anyway. (The "export server" that skips the start-up is done.)
15. **Lower resource use** – disable music/sound playback devices, background quality low, cap the render
    loop while waiting.

## Wider support
16. ~~Build 412 (4.7.2) replays~~ – done: the current game plays them with a player-id width switch
    (docs/OLD_REPLAYS.md), no old install needed.
21. **Exports without Steam** (connection popup) – findings so far:
    - No existing switch: the exe reads no command line of its own (only the CRT touches `GetCommandLine`),
      `Config.txt` has no offline key, `steam_appid.txt` is already present (it only prevents the Steam
      relaunch), and Steam's own offline mode needs a running Steam client.
    - The old "crash on Play offline" was our bug: `Switch_To_Offline` (`0x60bc40`) is `ret 8` and the DLL
      called it without stack arguments. Fixed; calling it is harmless but the popup stays (it only sets
      network object +0x2d, which is uninitialised, i.e. usually already non-zero).
    - The popup `M_popup_connecting` reads the "Network" menu variables (struct at menu manager+0xe0,
      updated by `0x60c980`). Its "Play offline" button is greyed out by `!Network.hasUserID`; patching
      `0x60cc4c` (`mov byte [esi+0x2e],0` -> 1) enables the button, but the popup still stays.
    - Forcing isConnectedToCloud / !isConnecting / !isWaitingForSteamAuthentication (menu variables only, or
      the real network object fields +0x2c/+0x40) only turns the spinner into a check mark.
    - Injected input doesn't reach the menu: posted window messages and synthetic SDL events (motion, button,
      active-event via an `SDL_PollEvent` hook) had no effect. The input path (event queue `0x830fe0` ->
      `0x9085f0`, partly unreadable in Ghidra) is the next thing to read.
    - Next leads: (1) find the menu button whose action list holds the `Switch_To_Offline` action instance
      (vtable `0xf14078`, two instances in the heap) and call its press handler from the frame hook;
      (2) the menu-script variable `main.connectingAtStart` (gates the main menu and chat, set by menu
      actions): find its storage and what clears it; (3) skip the popup layer in the encoder's render pass.
22. **Vsync off in export mode** – measured ~13 % faster rendering with vsync off; set the D3D present
    interval to immediate from the DLL (don't touch Config.txt).
17. **Other languages** – the kill-feed parser assumes English game text; add patterns per localisation.
18. **GUI / web front end** – browse replays, preview kill moments on a timeline, tick what to export.
19. **Batch from the replay browser's online IDs** – export someone else's shared match ID when online
    services are available (private servers).
20. **Replay file parser** – decode the `.b/.c` blocks (positions, abilities) for analytics without the game,
    building on the community's earlier format notes.
