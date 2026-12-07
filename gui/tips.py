"""Hover explanations for the GUI, by widget text (labels, buttons, checkboxes) and by the attribute name of
the variable behind an input field. apply(app) attaches them after the window is built."""
from __future__ import annotations

TEXT = {
    # toolbar / status
    "Game folder:": "Where Awesomenauts is installed. Found automatically in your Steam folders; use Browse... "
                    "if it isn't.",
    "Browse...": "Pick the Awesomenauts folder (Steam: right-click the game > Manage > Browse local files).",
    "Reload replays": "Read the replay list again, e.g. after playing new matches.",
    "Setup...": "First-time setup: find the game, install the exporter into it and get a video encoder (ffmpeg).",

    # tab 1 - replays
    "Filter": "Narrow down the replay list. Nothing here starts the game.",
    "Player name contains": "Only replays with a player whose name contains this text (any team).",
    "Character": "Only replays where the recording player (or anyone, see 'played by anyone') played this naut.",
    "played by anyone": "Character filter: match replays where any player picked that naut, not only you.",
    "Map": "Only replays on this map.",
    "Date from": "Only replays recorded on or after this date (YYYY-MM-DD).",
    "to": "Only replays recorded on or before this date (YYYY-MM-DD).",
    "Version": "Only replays of this game version (423 = the current 5.0.1a, 412 = 4.7.2).",
    "playable only (build 423 can export)": "Hide replays the exporter can't play back (game versions older than "
                                            "4.7.2). They can still be searched, just not exported.",
    "Apply filter": "Filter the list with the settings above.",
    "Reset": "Clear all filters.",
    "Search moments in selected...": "Go to tab 2 and search only the replays you selected (highlighted) here. "
                                     "Ctrl-click or Shift-click to select several.",
    "Add whole matches of selected replays to moments": "Add each selected replay as one clip of the whole "
                                                        "match to the list in tab 2.",

    # tab 2 - moments
    "Find moments (no game needed)": "Moments come from the kill feed saved with every replay, so searching is "
                                     "instant and never starts the game.",
    "Find:": "What to look for. Tick one or more.",
    "multikills": "Double, triple, ... kills by the tracked player (kills at most 'window s' seconds apart).",
    "kills": "Every kill by the tracked player.",
    "deaths": "Every time the tracked player died (the camera follows them; the killer is listed).",
    "first bloods": "The first kill of a match, if the tracked player made it.",
    "killing sprees": "When the tracked player starts a killing spree.",
    "first bloods / sprees by anyone": "First bloods and killing sprees of every player, not only the tracked one.",
    "Track player": "Whose moments to find and who the camera follows. Empty = whoever recorded the replay "
                    "(that's you, for your own replays).",
    "character": "Only moments where the tracked player played this naut. Empty = any naut.",
    "min kills": "Multikills: the least number of kills (2 = double kill and up, 3 = triple and up).",
    "window s": "Multikills: the most seconds between two kills that still count as one multikill.",
    "pre s": "Seconds of video before the moment.",
    "post s": "Seconds of video after the moment.",
    "all filtered replays": "Search every replay that is in the (filtered) list in tab 1.",
    "replays selected in tab 1": "Search only the replays you selected (highlighted) in tab 1 - e.g. one "
                                 "specific match.",
    "add to the list (don't replace)": "Keep the moments already in the list and add the new ones.",
    "Search": "Find the moments (instant, no game needed).",
    "Check all": "Tick every moment (ticked = will be exported).",
    "Check none": "Untick every moment.",
    "Check highlighted": "Tick the rows you selected (highlighted) with the mouse.",
    "Uncheck highlighted": "Untick the rows you selected (highlighted) with the mouse.",
    "Remove checked": "Remove the ticked moments from the list.",
    "+ overview stills for checked": "For each ticked moment, also add a 2-second whole-map shot (plus a PNG).",
    "+ whole matches for checked": "For each ticked moment, also add its whole match as one clip.",
    "Load clip list...": "Load a clip list saved earlier (or made by a script).",
    "Save checked as clip list...": "Save the ticked moments to a file, e.g. to export them later or from the "
                                    "command line.",

    # tab 3 - export
    "Presets": "Save all export settings under a name and load them later.",
    "Load": "Load the chosen preset.",
    "Save": "Save the current settings as a preset (asks for a name if none is chosen).",
    "Defaults": "Reset every export setting to its default.",
    "Quality": "Video encoder. nvenc = fast small MP4 on NVIDIA graphics cards (default when available); "
               "x264-high/average = MP4 on any PC (slower); mpeg-* = the game's own encoder (big files, needs no "
               "ffmpeg); custom = your own ffmpeg flags.",
    "CQ (nvenc)": "nvenc quality: lower = better and bigger. 19-23 looks good; 28+ is visibly compressed.",
    "Encoder flags": "Advanced: your own ffmpeg video flags instead of the quality preset, e.g. "
                     "-vcodec h264_nvenc -cq 19. Leave empty normally.",
    "FPS": "Frames per second of the video.",
    "Resolution": "Size of the video. It doesn't depend on your screen or the game window.",
    "Camera": "(per clip) = what each moment asks for (normally: follow the tracked player); follow = follow the "
              "tracked player; auto / auto-red / auto-blue = the game's automatic camera; overview = the whole "
              "map; frame = a still camera around the fight (found automatically); position = a still camera "
              "where you say (x, y, zoom).",
    "Slow motion / speed": "Playback speed while recording: 0.5 = half-speed slow motion (the video gets twice "
                           "as long), 2 = double speed.",
    "x": "Camera 'position': horizontal centre of the view, in game units.",
    "y": "Camera 'position': vertical centre of the view, in game units (up is positive).",
    "zoom": "Camera 'position': visible width in game units (the normal game view is about 2). Camera 'frame': "
            "type a width here to always use that size (only the location is found); empty = automatic.",
    "In-game checkboxes": "The same options as the game's own export window: what is drawn in the video and "
                          "what you hear.",
    "minimap": "Show the minimap.",
    "chat": "Show the chat box (bottom left).",
    "topbar": "Show the score bar with the nauts' portraits at the top.",
    "gameplay messages": "Show the big messages in the middle ('X has killed Y!', 'Double Kill').",
    "bought items": "Show the bought-upgrade icons.",
    "skill dock": "Show the skill bar with health at the bottom.",
    "music": "Record the music.",
    "sound": "Record the game sounds.",
    "Convert": "What happens with the game's video afterwards. auto = only convert the game's MPEG files to MP4; "
               "nvenc / x264 = always re-encode; none = keep it as it is.",
    "CRF": "Quality of the conversion (lower = better and bigger; 18-23 is good).",
    "Snapshot PNG at": "Also save a still image this many seconds into each clip.",
    "Output folder": "Where the videos (and a results file) are saved.",
    "Workers": "How many copies of the game export at the same time (1-3). Faster, but each needs about 1.8 GB "
               "of memory.",
    "Game window": "Run the game in a window of this size while exporting instead of full screen. The videos keep "
                   "the resolution above. Empty = the game's own setting.",
    "hidden": "Hide the game window completely while it exports (it keeps working in the background).",
    "mute game sound": "Keep your speakers quiet while exporting. The videos still get their sound.",
    "Extra job lines": "Advanced: extra instructions for the exporter, one per line (see docs/USAGE.md, 'Job "
                       "files'). Leave empty normally.",
    "Export server": "Keeps the game running between exports, so each export doesn't wait ~45 s for the game to "
                     "start. Useful when you export many batches.",
    "use running export server(s)": "Send exports to the running server(s) instead of starting the game.",
    "Start server": "Start game instances that wait for exports (as many as 'Workers').",
    "Stop servers": "Close the export server game instances.",
    "Export checked clips": "Export every ticked moment from tab 2. The game starts, exports and closes again.",
    "Cancel": "Stop the export after the current clip.",
    "Open output folder": "Open the folder with the finished videos.",
    "Re-export failed/dialog clips": "Export again only the clips that failed or that recorded the "
                                     "'Connecting to Steam' screen.",
    "Log": "What the exporter is doing, step by step.",
    "Results": "Each finished (or failed) clip.",
    "...": "Browse for a folder or file.",
    "Stop": "Stop what is running.",
}

# input fields by the App attribute name of their variable (in app.v for the export tab)
VAR = {
    "f_player": TEXT["Player name contains"], "f_char": TEXT["Character"], "f_map": TEXT["Map"],
    "f_from": TEXT["Date from"], "f_to": TEXT["to"], "f_version": TEXT["Version"],
    "mq_player": TEXT["Track player"], "mq_char": TEXT["character"], "mq_min": TEXT["min kills"],
    "mq_window": TEXT["window s"], "mq_pre": TEXT["pre s"], "mq_post": TEXT["post s"],
    "game_var": TEXT["Game folder:"], "preset_var": TEXT["Presets"],
}
EXPORT_VAR = {
    "quality": TEXT["Quality"], "cq": TEXT["CQ (nvenc)"], "encoder_flags": TEXT["Encoder flags"],
    "fps": TEXT["FPS"], "resolution": TEXT["Resolution"], "camera": TEXT["Camera"],
    "speed": TEXT["Slow motion / speed"], "x": TEXT["x"], "y": TEXT["y"], "zoom": TEXT["zoom"],
    "convert": TEXT["Convert"], "crf": TEXT["CRF"], "output": TEXT["Output folder"], "workers": TEXT["Workers"],
    "window": TEXT["Game window"], "snapshot_at": TEXT["Snapshot PNG at"],
}


def apply(app, tip) -> int:
    """Attach the explanations to every matching widget of the app; returns how many got one."""
    by_var = {}
    for attr, text in VAR.items():
        var = getattr(app, attr, None)
        if var is not None:
            by_var[str(var)] = text
    for key, text in EXPORT_VAR.items():
        var = getattr(app, "v", {}).get(key)
        if var is not None:
            by_var[str(var)] = text
    done = 0
    stack = [app.root]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        if getattr(w, "_has_tip", False):
            continue
        text = None
        try:
            label = str(w.cget("text"))
        except Exception:                                   # noqa: BLE001 - widgets without a text option
            label = ""
        text = TEXT.get(label.strip()) or TEXT.get(label.replace(" ", "_").strip())
        if not text:
            try:
                text = by_var.get(str(w.cget("textvariable")))
            except Exception:                               # noqa: BLE001
                text = None
        if text:
            tip(w, text)
            w._has_tip = True
            done += 1
    return done
