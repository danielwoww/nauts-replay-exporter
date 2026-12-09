"""Build export jobs, run the game (one-shot instances or a running export server) and collect the videos."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

NO_WINDOW = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW: no console pop-ups for helpers

from . import game as G

# in-game encoder choices -> codec number in the export options
QUALITY = {"nvenc": 3, "mpeg-optimal": 0, "mpeg-high": 1, "mpeg-low": 2, "x264-high": 3, "x264-average": 4,
           "custom": 6}
# "nvenc" = the x264-high slot with its ffmpeg flags replaced by the exporter (writes .mp4 via ffmpeg-gpl)
NVENC_FLAGS = "-vcodec h264_nvenc -preset p4 -rc vbr -cq {cq} -b:v 0 -pix_fmt yuv420p"
MP4_QUALITIES = {"nvenc", "x264-high", "x264-average"}
CAMERAS = ("follow", "auto", "auto-red", "auto-blue", "position", "overview", "frame")
SPEEDS = (0.125, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0)        # the replay viewer only accepts powers of two
CHECKBOXES = ("minimap", "chat", "topbar", "gameplay_messages", "bought_items", "skill_dock", "music", "sound")
DEFAULT_FLAGS = {"minimap": True, "chat": True, "topbar": False, "gameplay_messages": True,
                 "bought_items": False, "skill_dock": True, "music": False, "sound": True}


@dataclass
class Clip:
    """One video to export. `start`/`duration` are seconds on the replay timeline (= kill-feed times);
    with speed != 1 the video lasts duration / speed."""
    id: str
    replay: str                     # replay folder name, e.g. Replay_2026_01_31_20_15_00
    replay_id: str                  # replayID from Replays.info
    start: float
    duration: float
    name: str = ""                  # output file name (without extension); default <replay>_<id>
    player: str = ""                # player to follow (camera=follow)
    camera: str = ""                # follow | auto | auto-red | auto-blue | position | overview | frame
    x: float | None = None          # camera=position: world coordinates of the view centre ...
    y: float | None = None
    zoom: float | None = None       # ... and visible width in world units (>= 1.96)
    speed: float | None = None      # playback speed while recording: 0.5 = slow motion, 2 = fast
    version: int | None = None      # Replays.info version of the replay (412 replays need a reader tweak)
    snapshot: float | None = None   # also save a PNG this many seconds into the video
    frame: list | None = None       # camera=frame: [[time, player], ...] to keep in view (default: from meta)
    refollow: bool = False          # replay merged from two recordings (splits.py): choose the player after a jump
    meta: dict = field(default_factory=dict)


@dataclass
class Settings:
    fps: int = 60
    resolution: str = "1920x1080"
    quality: str = "nvenc"          # see QUALITY
    cq: int = 21                    # NVENC constant quality (lower = better, bigger)
    encoder_flags: str = ""         # override the flags of the nvenc/x264-high slot completely
    camera: str = "follow"
    player: str = ""
    speed: float = 1.0
    flags: dict = field(default_factory=lambda: dict(DEFAULT_FLAGS))
    convert: str = "auto"           # auto (only re-encode MPEG-1 output) | nvenc | x264 | none
    crf: int = 21                   # quality of that conversion
    output: Path = Path("clips")
    workers: int = 1
    server: bool = False            # submit to running export servers instead of starting the game
    game: Path | None = None
    timeout: float = 6 * 3600
    extra: list = field(default_factory=list)   # raw job directives, e.g. ["probe 1", "offline 0"]
    window: str = ""                # "1280x720": run the game windowed at that size (Config.txt untouched)
    hidden: bool = False            # hide the game window while it exports
    mute: bool = False              # mute the game's sound output while exporting (videos keep their sound)
    offline_wait: int = 20          # Steam running but the game's servers not answering: seconds to wait
                                    # before the DLL closes the "Connecting to Steam" popup anyway


def load_clips(path: Path) -> list[Clip]:
    return [Clip(**c) for c in json.loads(Path(path).read_text(encoding="utf-8"))]


def save_clips(clips: list[Clip], path: Path) -> None:
    Path(path).write_text(json.dumps([asdict(c) for c in clips], indent=1, ensure_ascii=False), encoding="utf-8")


def frame_points(c: Clip) -> list[list]:
    """camera=frame: (time, player) points the fixed camera must show, from the clip's kill data: the tracked
    player 2 s before and at each kill, each victim 1 s and 0.3 s before its death (kill-feed times are whole
    seconds). Without kill data: the tracked player in the middle of the clip."""
    if c.frame:
        return [list(p) for p in c.frame]
    m, me = c.meta or {}, c.player
    kills = []
    if m.get("kills") and m.get("victims"):
        kills = list(zip(m["kills"], m["victims"]))
    elif m.get("victim") and m.get("time") is not None:
        kills = [(m["time"], m["victim"])]
    if m.get("killer") and m.get("killer") != me and m.get("time") is not None:     # a death: frame the killer too
        kills = [(m["time"], m["killer"])]
    pts = []
    for t, victim in kills:
        pts += [[t - 2.0, me], [t, me], [t - 1.0, victim], [t - 0.3, victim]]
    if not pts and me:
        pts = [[c.start + c.duration / 2, me]]
    if len(pts) > 12:                                   # the DLL keeps 12 points: spread them over the clip
        pts = [pts[round(i * (len(pts) - 1) / 11)] for i in range(12)]
    return [[round(max(0.0, t), 2), who] for t, who in pts if who]


def _quote(name: str) -> str:
    """Player names in job files: %XX-escaped UTF-8 (spaces, '@', ',' and non-ASCII are safe)."""
    from urllib.parse import quote
    return quote(str(name), safe="")


def _frame_arg(pts: list[list]) -> str:
    return ",".join(f"{t:g}@{_quote(who)}" for t, who in pts)


def _flag_string(flags: dict) -> str:
    return "".join("1" if flags.get(k, DEFAULT_FLAGS[k]) else "0" for k in CHECKBOXES)


def job_text(clips: list[Clip], s: Settings) -> str:
    if s.quality not in QUALITY:
        raise SystemExit(f"unknown quality {s.quality}; choose from {', '.join(QUALITY)}")
    lines = ["# generated by nautsexport", f"fps {s.fps}", f"resolution {s.resolution}",
             f"codec {QUALITY[s.quality]}", f"camera {s.camera}", f"flags {_flag_string(s.flags)}"]
    if s.quality == "nvenc" or s.encoder_flags:
        lines.append("encoder " + (s.encoder_flags or NVENC_FLAGS.format(cq=s.cq)))
    if s.player:
        lines.append(f"player {s.player}")
    if s.speed and s.speed != 1:
        lines.append(f"speed {s.speed:g}")
    lines.append(f"mute {int(bool(s.mute))}")
    lines.append(f"offline_wait {int(s.offline_wait)}")
    lines += list(s.extra)
    for c in clips:
        extra = []
        if c.player:
            extra.append("player=" + _quote(c.player))
        if c.camera:
            extra.append("camera=" + c.camera)
        if c.version:
            extra.append(f"version={c.version}")
        if c.refollow:
            extra.append("refollow=1")
        if (c.camera or s.camera) == "frame":
            pts = frame_points(c)
            if pts:
                extra.append("frame=" + _frame_arg(pts))
        for k in ("x", "y", "zoom", "speed"):
            v = getattr(c, k)
            if v is not None:
                extra.append(f"{k}={v:g}")
        lines.append(f"clip {c.id} {c.replay} {c.replay_id} {int(c.start)} {max(1, round(c.duration))} " + " ".join(extra))
    return "\n".join(lines) + "\n"


def split_by_replay(clips: list[Clip], workers: int) -> list[list[Clip]]:
    """Give every worker whole replays (two instances must never encode the same replay: the game names
    output files <replay>_0001, _0002, ...), balancing the estimated work. Within a replay, clips are
    sorted by start time."""
    groups: dict[str, list[Clip]] = {}
    for c in clips:
        groups.setdefault(c.replay, []).append(c)
    cost = lambda g: sum(15 + c.start / 40 + c.duration / max(c.speed or 1, 0.125) for c in g)  # seek + render
    buckets: list[list[Clip]] = [[] for _ in range(max(1, workers))]
    load = [0.0] * len(buckets)
    for g in sorted(groups.values(), key=cost, reverse=True):
        i = load.index(min(load))
        buckets[i].extend(sorted(g, key=lambda c: c.start))
        load[i] += cost(g)
    return [b for b in buckets if b]


def safe_filename(name: str) -> str:
    """Windows-safe file name (player names may contain characters such as | < > : ? *)."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:150] or "clip"


def _ffmpeg() -> str:
    """ffmpeg on PATH, else the full build installed for the game's encoder (`ffmpeg install`)."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    game = G.find_game_dir()
    gpl = G.encoder_dir(game) / "ffmpeg-gpl" / "ffmpeg_windows.exe" if game else None
    return str(gpl) if gpl and gpl.exists() else "ffmpeg"


def convert(src: Path, dst: Path, s: Settings) -> Path:
    mode = s.convert
    if mode == "auto":
        mode = "none" if src.suffix.lower() == ".mp4" else "nvenc"
    if mode == "none":
        dst = dst.with_suffix(src.suffix)
        shutil.move(src, dst)
        return dst
    dst = dst.with_suffix(".mp4")
    v = (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(s.crf), "-b:v", "0"] if mode == "nvenc"
         else ["-c:v", "libx264", "-preset", "medium", "-crf", str(s.crf)])
    subprocess.run([_ffmpeg(), "-v", "error", "-y", "-i", str(src), *v, "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dst)],
                   check=True, creationflags=0x4000 | NO_WINDOW)   # BELOW_NORMAL_PRIORITY_CLASS, no console
    src.unlink()
    return dst


def snapshot(video: Path, at: float, png: Path) -> None:
    subprocess.run([_ffmpeg(), "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", str(png)],
                   check=True, creationflags=0x4000 | NO_WINDOW)


def phase_timings(log_path: Path) -> dict:
    """{clip id: {"load_s": replay load (if this clip loaded one), "render_s": seek + render + encode}}."""
    if not log_path.exists():
        return {}
    def secs(line):
        h, m, rest = line[:12].split(":")
        return int(h) * 3600 + int(m) * 60 + float(rest)
    out, load_t, loaded, cur, cur_t = {}, None, None, None, None
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if len(line) < 13 or line[2] != ":":
            continue
        msg = line[13:]
        if msg.startswith("SearchAndWatchReplay"):
            load_t = secs(line)
        elif msg.startswith("replay loaded") and load_t is not None:
            loaded = round(secs(line) - load_t, 1)
        elif msg.startswith("applyOptions clip "):
            cur, cur_t = msg.split()[2].rstrip(":"), secs(line)
        elif msg.startswith("clip ") and " done -> " in msg and cur:
            out[cur] = {"render_s": round(secs(line) - cur_t, 1)}
            if loaded is not None:
                out[cur]["load_s"] = loaded
                loaded = None
    return out


def connection_dialog_recorded(video: Path, times=(0.5, 1.5)) -> bool:
    """True if the game's "Establishing connection... Connecting to Steam" screen is in the video: two
    full-width teal lines at ~43 % and ~57 % of the frame height (measured on 640x360 frames)."""
    w, h = 640, 360
    for t in times:
        raw = subprocess.run([_ffmpeg(), "-v", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-"],
                             capture_output=True, creationflags=0x4000 | NO_WINDOW).stdout
        if len(raw) != w * h * 3:
            continue
        def teal_row(lo, hi, g_min):
            for y in range(int(lo * h), int(hi * h) + 1):
                row = raw[y * w * 3:(y + 1) * w * 3]
                n = sum(1 for x in range(0, w * 3, 3 * 4)                   # every 4th pixel
                        if row[x] < 70 and row[x + 1] > g_min and row[x + 2] > g_min and row[x + 1] > 2 * row[x])
                if n > 0.9 * (w // 4):
                    return True
            return False
        if teal_row(0.41, 0.46, 80) and teal_row(0.54, 0.59, 50):     # bright top line, dimmer bottom line
            return True
    return False


def write_job(path: Path, clips: list[Clip], s: Settings) -> None:
    """Write atomically: the export server polls its queue folder and must never see half a job."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(job_text(clips, s), encoding="utf-8")
    tmp.replace(path)


def window_args(window: str = "", hidden: bool = False, offline_wait: int | None = None) -> list[str]:
    out = ["-nautswindow", window] if window else []
    if offline_wait is not None:
        out += ["-nautsofflinewait", str(int(offline_wait))]
    return out + (["-nautshidden"] if hidden else [])


def start_game(game: Path, *args: str) -> subprocess.Popen:
    return subprocess.Popen([str(game / "Awesomenauts.exe"), *args], cwd=game, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=0x4000)   # below-normal priority


def export(clips: list[Clip], s: Settings, log=print) -> dict:
    """Export clips with the game's own encoder. Returns {clip id: result dict}."""
    game = G.game_dir(s.game)
    if not clips:
        return {}
    for c in clips:
        if c.speed is not None and c.speed not in SPEEDS:
            raise SystemExit(f"clip {c.id}: speed must be one of {SPEEDS}")
    G.require_steam(log)
    G.install_exporter(game)
    from .splits import add_replay_id, find_splits, is_merge, load_manifest, merge, missing_ids
    rdir = G.replays_dir(game)
    wanted = {c.replay for c in clips}
    for sp in find_splits(rdir):         # a match recorded as two replays: merge it first (splits.py)
        if not sp.problem and not sp.merged and wanted & {p.folder for p in sp.parts}:
            log(f"{' + '.join(p.folder for p in sp.parts)}: one match recorded as two replays "
                f"- merged into {merge(rdir, sp)}")
    for p in missing_ids(rdir):          # recorded before version 4: no replay ID, the game can't be told to open it
        if p.folder in wanted:
            log(f"{p.folder}: no replay ID (recorded before version 4) - copy with an ID: {add_replay_id(rdir, p)}")
    merged = load_manifest(rdir)
    part_of = {p["folder"]: f for f, m in merged.items() for p in m["parts"]}
    for c in clips:                      # also for clip lists written before the merge or by hand
        if c.replay in part_of:          # a part of a merged match: the game can't load it by ID - use the merge
            c.replay = part_of[c.replay]; c.replay_id = merged[c.replay]["replay_id"]
        if is_merge(merged.get(c.replay)):
            c.refollow = True
    out_dir = Path(s.output); out_dir.mkdir(parents=True, exist_ok=True)
    enc = G.encoder_dir(game)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    by_id = {c.id: c for c in clips}
    results: dict[str, dict] = {}
    workers = []

    if s.server:
        from . import server
        queues = server.running_queues()
        if not queues:
            raise SystemExit("no export server running - start one with `python -m nautsexport server start`")
        for i, part in enumerate(split_by_replay(clips, len(queues))):
            q = queues[i]
            job = q["queue"] / f"job_{stamp}_{i}.job"
            write_job(job, part, s)
            workers.append({"res": job.with_name(job.name + ".result"), "seen": 0, "job": job,
                            "alive": (lambda pid=q["pid"]: server.pid_alive(pid)), "done": False})
            log(f"server {q['index']}: queued {len(part)} clips from {len({c.replay for c in part})} replays")
    else:
        jobs_dir = out_dir / "_jobs"; jobs_dir.mkdir(exist_ok=True)
        for i, part in enumerate(split_by_replay(clips, s.workers)):
            job = (jobs_dir / f"job_{stamp}_{i}.txt").resolve()
            write_job(job, part, s)
            res = job.with_name(job.name + ".result")
            res.unlink(missing_ok=True)
            if workers:
                time.sleep(5)                                 # stagger start-up (disk + GPU load)
            proc = start_game(game, "-nautsjob", str(job), *window_args(s.window, s.hidden))
            workers.append({"res": res, "seen": 0, "job": job, "alive": (lambda p=proc: p.poll() is None),
                            "done": False})
            log(f"worker {i}: {len(part)} clips from {len({c.replay for c in part})} replays (log {job.name}.log)")

    t0 = time.time()
    while True:
        for w in workers:
            if w["done"]:
                continue
            alive = w["alive"]()
            lines = w["res"].read_text(encoding="utf-8").splitlines() if w["res"].exists() else []
            for line in lines[w["seen"]:]:
                kind, _, rest = line.partition(" ")
                cid, _, arg = rest.partition(" ")
                if kind == "done" and cid in by_id:
                    c = by_id[cid]
                    name = safe_filename(c.name or f"{c.replay}_{c.id}")
                    try:
                        out = convert(enc / arg, out_dir / name, s)
                        r = results.setdefault(cid, {})
                        r.update(status="ok", file=str(out))
                        if connection_dialog_recorded(out):
                            r.update(status="dialog", error="the game's connection dialog was recorded - "
                                     "re-export this clip (job directive 'offline 0' set, or an unknown game state)")
                            log(f"{cid}: WARNING connection dialog recorded in {out.name}")
                        if c.snapshot is not None:
                            png = out.with_suffix(".png")
                            snapshot(out, c.snapshot, png)
                            r["snapshot"] = str(png)
                        log(f"{cid}: {out.name}")
                    except Exception as e:                    # keep going; report at the end
                        results[cid] = {"status": "error", "error": str(e)}
                        log(f"{cid}: collecting failed: {e}")
                elif kind == "info" and cid in by_id:
                    parts = arg.split()
                    if parts and parts[0] == "bounds":
                        results.setdefault(cid, {})["map_bounds"] = [float(v) for v in parts[1:5]]
                    elif parts and parts[0] == "frame":         # camera=frame: the fitted x, y, width
                        results.setdefault(cid, {})["frame"] = dict(zip(("x", "y", "zoom"), map(float, parts[1:4])))
                elif kind == "fail":
                    results[cid] = {"status": "failed", "error": arg}
                    log(f"{cid}: FAILED ({arg})")
                elif kind == "error":
                    log(f"exporter error: {rest} - see {w['job'].name}.log")
                    w["done"] = True
                elif kind in ("jobdone", "exit"):
                    w["done"] = True
            w["seen"] = len(lines)
            if not alive and not w["done"]:
                w["done"] = True
                if s.server:
                    log(f"export server for {w['job'].name} stopped unexpectedly")
        if all(w["done"] for w in workers):
            break
        if time.time() - t0 > s.timeout:
            log("timeout")
            break
        time.sleep(1)
    for c in clips:
        results.setdefault(c.id, {"status": "missing"})
    for w in workers:                                         # per-clip timing breakdown from the job logs
        for cid, t in phase_timings(Path(str(w["job"]) + ".log")).items():
            if cid in results:
                results[cid]["timings"] = t
    (out_dir / f"results_{stamp}.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    ok = sum(r.get("status") == "ok" for r in results.values())
    log(f"finished in {time.time() - t0:.0f}s: {ok}/{len(clips)} clips in {out_dir}")
    return results
