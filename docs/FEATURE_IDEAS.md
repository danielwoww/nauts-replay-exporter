# Feature ideas

Roughly ordered by value / effort.

Done in v0.2: native NVENC output (`--quality nvenc`, default), slow motion / fast forward (`--speed`),
export servers (`server start`), condition-based waits and per-clip timing in `results_*.json`.
Done in v0.3: exports without Steam (offline mode). Done in v0.4: Steam running but unreachable, muting the
game while exporting, real character names, a one-file app with installer and setup window, a guide.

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
21. ~~Exports without Steam~~ – done (offline mode, docs/HOW_IT_WORKS.md): the DLL runs the main menu's
    `main.connectingAtStart = false` action, which is what the game's "Play offline" button leads to. Dead
    ends found on the way: there is no command-line or Config.txt offline switch; `Switch_To_Offline`
    (`0x60bc40`, `ret 8` - the old crash was calling it without stack arguments) doesn't close the popup;
    forcing the Network menu variables or the Steam network object fields doesn't either; synthetic SDL
    input doesn't reach the menu. "Steam running but back-end unreachable" is done too (v0.4: wait
    `offline_wait` seconds for the connection, then the same action).
22. **Vsync off in export mode** – measured ~13 % faster rendering with vsync off; set the D3D present
    interval to immediate from the DLL (don't touch Config.txt).
17. **Other languages** – the kill-feed parser assumes English game text; add patterns per localisation.
18. ~~GUI~~ – done (gui/, packaged as one .exe). Next: preview kill moments on a timeline, thumbnails.
23. **Code-signed app** – sign `Nauts Replay Exporter.exe` so Windows SmartScreen doesn't warn on first run.
24. **Auto-update** – check the GitHub releases page at start-up and offer the new version.
19. **Batch from the replay browser's online IDs** – export someone else's shared match ID when online
    services are available (private servers).
20. **Replay file parser** – decode the `.b/.c` blocks (positions, abilities) for analytics without the game,
    building on the community's earlier format notes.
