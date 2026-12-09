"""nautsexport command line. Run `python -m nautsexport -h` (or `<command> -h`) for help."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import finders, game as G, jobs as J
from .replays import class_name, iter_replays, read_replay


def _replays(args):
    game = G.game_dir(args.game_dir)
    version = None if args.all_versions else G.PLAYABLE_VERSIONS
    return list(iter_replays(G.replays_dir(game), version))


# ---------------------------------------------------------------- commands
def cmd_replays(args):
    for r in _replays(args):
        if args.player and not r.player(args.player):
            continue
        if args.character and not r.players_of_class(class_name(args.character)):
            continue
        lp = r.local_player
        print(f"{r.name}  {r.map:14} v{r.version} {r.duration / 60:5.1f} min  id {r.replay_id}  "
              f"you: {lp.name + ' (' + lp.class_name + ')' if lp else '-'}")


def cmd_find(args):
    replays = _replays(args)
    if args.what == "multikills":
        clips = finders.multikill_clips(replays, args.player, args.character, args.min_kills, args.window,
                                        args.pre, args.post, args.camera)
    else:
        clips = finders.kill_clips(replays, args.player, args.character, args.pre, args.post,
                                   deaths=args.what == "deaths", camera=args.camera)
    if args.overview:
        clips += finders.overview_stills(clips)
    J.save_clips(clips, Path(args.out))
    labels = {}
    for c in clips:
        labels[c.meta.get("label", args.what)] = labels.get(c.meta.get("label", args.what), 0) + 1
    print(f"{len(clips)} clips in {len({c.replay for c in clips})} replays {labels} -> {args.out}")


def cmd_export(args):
    clips = J.load_clips(Path(args.clips))
    if args.ids:
        want = set(args.ids)
        clips = [c for c in clips if c.id in want]
    if args.limit:
        clips = clips[:args.limit]
    out = Path(args.output)
    if args.skip_existing:
        clips = [c for c in clips if not any(out.glob(f"{c.name or c.replay + '_' + c.id}.*"))]
    if args.track_player or args.track_character:
        game = G.game_dir(args.game_dir)
        keep = []
        for c in clips:
            r = read_replay(G.replays_dir(game) / c.replay)
            name = r and finders.resolve_player(r, args.track_player, args.track_character)
            if name:
                c.player = name
                keep.append(c)
            else:
                print(f"{c.id}: nobody to track in {c.replay} - skipped")
        clips = keep
    for c in clips:                       # command-line camera overrides the clip file
        if args.camera:
            c.camera = args.camera
        for k in ("x", "y", "zoom", "snapshot", "speed"):
            if getattr(args, k) is not None:
                setattr(c, k, getattr(args, k))
    s = J.Settings(fps=args.fps, resolution=args.resolution, quality=args.quality, cq=args.cq,
                   encoder_flags=args.encoder_flags or "", camera=args.camera or "follow",
                   flags={k: getattr(args, k) for k in J.CHECKBOXES}, convert=args.convert, crf=args.crf,
                   output=out, workers=args.workers, server=args.server, game=args.game_dir,
                   window=args.window or "", hidden=args.hidden, mute=args.mute_game,
                   offline_wait=args.offline_wait,
                   extra=[f"{k} {v:g}" for k, v in (("frame_min", args.frame_min), ("frame_margin", args.frame_margin),
                                                    ("frame_size", args.frame_size), ("frame_max", args.frame_max))
                          if v is not None] + (["clean_start 0"] if args.no_clean_start else []))
    if not clips:
        print("nothing to export"); return
    if G.is_running() and not args.server:
        print("note: Awesomenauts is already running; the exporter starts its own instance(s)")
    res = J.export(clips, s)
    sys.exit(0 if all(r.get("status") == "ok" for r in res.values()) else 1)


def cmd_install(args):
    G.install_exporter(G.game_dir(args.game_dir), Path(args.dll) if args.dll else G.DLL_SOURCE)
    print("exporter installed (inactive unless the game is started with -nautsjob)")


def cmd_repair_splits(args):
    from . import splits as S
    rdir = G.replays_dir(G.game_dir(args.game_dir))
    noid = [p for p in S.missing_ids(rdir) if not args.ids or p.folder in args.ids]
    for p in noid:
        print(f"{p.folder}: no replay ID (recorded before version 4) - "
              + ("would add a copy with an ID" if args.dry_run else f"copy with an ID: {S.add_replay_id(rdir, p)}"))
    if noid:
        print(f"{len(noid)} replays without a replay ID, {'to copy' if args.dry_run else 'copied now'}")
    found = [s for s in S.find_splits(rdir) if not args.ids or s.replay_id in args.ids]
    if not found:
        print("no matches recorded as two replays"); return
    todo = [s for s in found if not s.problem and not s.merged]
    for s in found:
        p1, p2 = s.parts[0], s.parts[-1]
        state = (f"merged: {s.merged}" if s.merged else f"skipped: {s.problem}" if s.problem
                 else "would merge" if args.dry_run else "merging")
        mmss = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"
        print(f"{s.replay_id}: {p1.folder} ({mmss(p1.start)}-{mmss(p1.end)}) + {p2.folder} "
              f"({mmss(p2.start)}-{mmss(p2.end)}) - {state}")
        if state == "merging":
            print(f"    -> {S.merge(rdir, s)}")
    print(f"{len(found)} split matches, {len(todo)} {'to merge' if args.dry_run else 'merged now'}")


def cmd_uninstall(args):
    print("original xinput1_3.dll restored" if G.uninstall_exporter(G.game_dir(args.game_dir)) else "not installed")


def cmd_status(args):
    game = G.game_dir(args.game_dir)
    print(f"game folder:  {game}")
    print(f"exporter:     {'installed' if G.exporter_installed(game) else 'not installed'}")
    print(f"steam:        {'running' if G.steam_running() else 'not running (exports use offline mode)'}")
    print(f"ffmpeg:       {json.dumps(G.ffmpeg_status(game))}")
    print(f"replays:      {sum(1 for _ in iter_replays(G.replays_dir(game), G.PLAYABLE_VERSIONS))} playable "
          f"(versions 412, 414-423)")


def cmd_server(args):
    from . import server
    if args.action == "start":
        server.start(args.count, args.game_dir, window=args.window or "", hidden=args.hidden,
                     offline_wait=args.offline_wait)
    elif args.action == "stop":
        server.stop()
    for st in server.status():
        print(json.dumps(st))


def cmd_ffmpeg(args):
    game = G.game_dir(args.game_dir)
    if args.action == "install":
        print("installed", G.install_ffmpeg(game, args.ffmpeg))
    elif args.action == "download":
        print(f"downloading {G.FFMPEG_DOWNLOAD_URL} (about 100 MB) ...")
        print("installed", G.download_ffmpeg(game, progress=lambda d, t: print(f"\r{d // 1048576} MB", end="")))
    elif args.action == "remove":
        G.remove_ffmpeg(game); print("removed; the game falls back to its bundled MPEG-1-only ffmpeg")
    elif args.action == "custom":
        G.set_custom_command(game, args.flags)
        print("customCommand.txt " + ("written" if args.flags else "removed"))
    print(json.dumps(G.ffmpeg_status(game), indent=1))


# ---------------------------------------------------------------- parser
def main(argv=None):
    ap = argparse.ArgumentParser(prog="nautsexport", description="Headless Awesomenauts replay exporter")
    ap.add_argument("--game-dir", help="game folder (default: $NAUTS_GAME_DIR, else found in the Steam library folders)")
    ap.add_argument("--all-versions", action="store_true",
                    help="also list replays from other game builds (they can't be exported)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("replays", help="list replays")
    p.add_argument("--player"); p.add_argument("--character")
    p.set_defaults(f=cmd_replays)

    p = sub.add_parser("find", help="find moments in replays and write a clip list (JSON)")
    p.add_argument("what", choices=["multikills", "kills", "deaths"])
    p.add_argument("--player", help="player name (default: whoever recorded the replay)")
    p.add_argument("--character", help="character, e.g. ayla (in-game or internal class name)")
    p.add_argument("--min-kills", type=int, default=2)
    p.add_argument("--window", type=float, default=5.0, help="max seconds between kills of a multikill")
    p.add_argument("--pre", type=float, default=8.0, help="seconds before the first kill")
    p.add_argument("--post", type=float, default=4.0, help="seconds after the last kill")
    p.add_argument("--camera", default="follow", choices=J.CAMERAS,
                   help="frame = fixed camera fitted around the fight (measured in the replay while exporting)")
    p.add_argument("--overview", action="store_true", help="also add a whole-map shot + PNG of every moment")
    p.add_argument("-o", "--out", default="clips.json")
    p.set_defaults(f=cmd_find)

    p = sub.add_parser("export", help="export a clip list with the game's own encoder")
    p.add_argument("clips", help="clip list JSON (from `find` or your own script)")
    p.add_argument("--ids", nargs="*"); p.add_argument("--limit", type=int)
    p.add_argument("-o", "--output", default="clips", help="output folder")
    p.add_argument("--skip-existing", action="store_true")
    p.add_argument("--workers", type=int, default=1, help="game instances in parallel (2-3; ~1.8 GB RAM each)")
    p.add_argument("--server", action="store_true", help="use running export servers (see `server start`)")
    p.add_argument("--window", metavar="WxH", help="run the game windowed at this size, e.g. 1280x720 "
                   "(videos keep --resolution; Config.txt is not changed)")
    p.add_argument("--hidden", action="store_true", help="hide the game window while exporting")
    p.add_argument("--mute-game", action="store_true", help="mute the game's sound while exporting "
                   "(the videos keep their sound; use --no-sound to leave it out of the videos)")
    p.add_argument("--offline-wait", type=int, default=20, metavar="S", help="Steam running but the game's "
                   "servers not answering: wait this long, then export in offline mode (default 20)")
    g = p.add_argument_group("what to track")
    g.add_argument("--track-player", help="follow this player name in every clip")
    g.add_argument("--track-character", help="follow whoever plays this character (e.g. ayla)")
    g.add_argument("--camera", choices=J.CAMERAS, help="override the clips' camera; frame = a fixed camera fitted "
                   "around the player and the victims (or killer) of each moment, measured in the replay")
    g.add_argument("--frame-min", type=float, help="camera=frame: smallest visible width (default 2.4; the "
                   "follow view is 1.96)")
    g.add_argument("--frame-margin", type=float, help="camera=frame: room around the players (default 1.1)")
    g.add_argument("--frame-max", type=float, help="camera=frame: widest automatic width (default 3.2; 0 = up to "
                   "the whole map)")
    g.add_argument("--frame-size", type=float, help="camera=frame: always use this width (world units); only the "
                   "kill location is measured")
    g.add_argument("--no-clean-start", action="store_true", help="don't reload a replay that already played "
                   "past a clip's start (with gameplay messages on, later kill messages would be recorded)")
    g.add_argument("--x", type=float, help="camera=position: view centre x (world units)")
    g.add_argument("--y", type=float, help="camera=position: view centre y")
    g.add_argument("--zoom", type=float, help="camera=position: visible width in world units")
    g.add_argument("--snapshot", type=float, help="also save a PNG this many seconds into each clip")
    g.add_argument("--speed", type=float, choices=list(J.SPEEDS),
                   help="playback speed while recording: 0.5/0.25/0.125 = slow motion, 2/4/8 = fast "
                        "(the video lasts duration / speed)")
    g = p.add_argument_group("video")
    g.add_argument("--quality", default="nvenc", choices=list(J.QUALITY),
                   help="in-game encoder. nvenc (default) and x264-* write MP4 directly and need a full ffmpeg "
                        "(`ffmpeg install`); mpeg-* use the game's own ffmpeg; custom hung in testing")
    g.add_argument("--cq", type=int, default=21, help="nvenc quality (lower = better, bigger)")
    g.add_argument("--encoder-flags", help='replace the encoder flags completely, e.g. "-vcodec hevc_nvenc -cq 24"')
    g.add_argument("--fps", type=int, default=60, choices=[24, 30, 60])
    g.add_argument("--resolution", default="1920x1080",
                   choices=["3840x2160", "2560x1440", "2048x1152", "1920x1080", "1600x900", "1280x720",
                            "1024x576", "960x540", "640x360"])
    g.add_argument("--convert", default="auto", choices=["auto", "nvenc", "x264", "none"],
                   help="re-encode the game's output to H.264 MP4; auto = only MPEG-1 output (nvenc = NVIDIA GPU)")
    g.add_argument("--crf", type=int, default=21, help="conversion quality (lower = better, bigger)")
    g = p.add_argument_group("in-game export checkboxes")
    for k in J.CHECKBOXES:
        g.add_argument("--" + k.replace("_", "-"), dest=k, default=J.DEFAULT_FLAGS[k],
                       action=argparse.BooleanOptionalAction)
    p.set_defaults(f=cmd_export)

    p = sub.add_parser("install", help="install the exporter DLL into the game folder")
    p.add_argument("--dll", help="path to a built xinput1_3.dll (default exporter/xinput1_3.dll)")
    p.set_defaults(f=cmd_install)
    sub.add_parser("uninstall", help="restore the game's original xinput1_3.dll").set_defaults(f=cmd_uninstall)

    p = sub.add_parser("repair-splits", help="merge matches the game recorded as two replays (disconnect + rejoin) "
                       "into one playable replay; the originals are kept")
    p.add_argument("ids", nargs="*", help="only these replayIDs / replay folders (default: all)")
    p.add_argument("--dry-run", action="store_true", help="only list them")
    p.set_defaults(f=cmd_repair_splits)
    sub.add_parser("status", help="show install / ffmpeg status").set_defaults(f=cmd_status)

    p = sub.add_parser("server", help="keep game instances running and feed them jobs (no start-up per export)")
    p.add_argument("action", choices=["start", "stop", "status"])
    p.add_argument("--count", type=int, default=1, help="number of server instances")
    p.add_argument("--window", metavar="WxH", help="run the servers windowed at this size")
    p.add_argument("--hidden", action="store_true", help="hide the server windows")
    p.add_argument("--offline-wait", type=int, default=20, metavar="S", help="Steam running but the game's "
                   "servers not answering: wait this long, then continue in offline mode (default 20)")
    p.set_defaults(f=cmd_server)

    p = sub.add_parser("ffmpeg", help="manage the ffmpeg the in-game encoder uses")
    p.add_argument("action", choices=["status", "install", "download", "remove", "custom"],
                   help="download = fetch the gyan.dev 'essentials' build (~100 MB) and install it")
    p.add_argument("--ffmpeg", help="ffmpeg.exe to install (default: the one on PATH)")
    p.add_argument("--flags", help='for "custom": encoder flags, e.g. "-vcodec h264_nvenc -cq 19" (omit to remove)')
    p.set_defaults(f=cmd_ffmpeg)

    args = ap.parse_args(argv)
    args.f(args)
