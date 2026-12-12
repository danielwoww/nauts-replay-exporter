"""GUI logic without tkinter: replay rows + filters, moment search, settings/presets, export runner, cancel.

Everything here calls the nautsexport package (replays/events/finders/jobs/game/server); nothing re-parses
replay files. Kept free of tkinter so it can be unit-tested and reused.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable

import nautsexport as nx
from nautsexport import events as E
from nautsexport import finders as F
from nautsexport import game as G
from nautsexport import jobs as J
from nautsexport.replays import Replay, class_name, display_name, map_display_name, map_id

WINDOW_SIZES = ("", "1920x1080", "1600x900", "1280x720", "960x540", "640x360")
RESOLUTIONS = ("3840x2160", "2560x1440", "2048x1152", "1920x1080", "1600x900", "1280x720",
               "1024x576", "960x540", "640x360")                 # the in-game list (same as cli.py)
FPS_CHOICES = (24, 30, 60)
CONVERT_MODES = ("auto", "nvenc", "x264", "none")
PER_CLIP = "(per clip)"                                          # camera choice: keep each clip's camera
APPDATA = Path(os.environ.get("APPDATA", Path.home())) / "nautsexport"
PRESETS_DIR = APPDATA / "gui_presets"


class GuiError(Exception):
    """A user-facing error (the package signals errors with SystemExit; we convert those)."""


def call(fn, *args, **kwargs):
    """Call a package function, turning SystemExit (its error signal) into GuiError."""
    try:
        return fn(*args, **kwargs)
    except SystemExit as e:
        raise GuiError(str(e.code if e.code is not None else e)) from None


# ---------------------------------------------------------------- environment / status
def find_game(path: str | None) -> Path | None:
    try:
        return G.game_dir(path or None)
    except SystemExit:
        return None


def steam_running() -> bool | None:
    """game.steam_running() if this version of the package has it (None = unknown)."""
    fn = getattr(G, "steam_running", None)
    if fn is None:
        return None
    try:
        return bool(fn())
    except Exception:                                       # noqa: BLE001
        return None


def status_info(game: Path | None) -> dict:
    """Game folder, exporter DLL and ffmpeg status (runs a subprocess: call from a worker thread)."""
    out = {"game": str(game) if game else None, "exporter": None, "ffmpeg": None, "ffmpeg_text": "?",
           "steam": steam_running()}
    if not game:
        return out
    out["exporter"] = G.exporter_installed(game)
    try:
        fs = G.ffmpeg_status(game)
        out["ffmpeg"] = fs
        if not fs.get("gpl_ffmpeg"):
            out["ffmpeg_text"] = "game's MPEG-1 only (run: ffmpeg install)"
        else:
            caps = [n for n in ("nvenc", "libx264") if fs.get(n)]
            out["ffmpeg_text"] = "full (" + (", ".join(caps) or "no nvenc/x264") + ")"
    except Exception as e:                                  # noqa: BLE001 - status must never crash
        out["ffmpeg_text"] = f"error: {e}"
    return out


# ---------------------------------------------------------------- replays
def count_replay_folders(replays_dir: Path) -> int:
    return sum(1 for d in replays_dir.glob("Replay_*") if d.is_dir())


def load_replays(replays_dir: Path, progress: Callable[[int, int], None] | None = None,
                 cancel: threading.Event | None = None) -> list[Replay]:
    """All replays of every version (iter_replays with version=None), with progress callbacks."""
    total = count_replay_folders(replays_dir)
    out: list[Replay] = []
    for r in nx.iter_replays(replays_dir, None):
        out.append(r)
        if progress and len(out) % 25 == 0:
            progress(len(out), total)
        if cancel is not None and cancel.is_set():
            break
    if progress:
        progress(len(out), len(out))
    return out


def replay_datetime(r: Replay) -> datetime | None:
    if r.datetime:
        return r.datetime
    try:                                                    # fall back to the folder name
        return datetime.strptime(r.name.removeprefix("Replay_"), "%Y_%m_%d_%H_%M_%S")
    except ValueError:
        return None


def playable(r: Replay) -> bool:
    return r.version in G.PLAYABLE_VERSIONS


def mmss(t: float) -> str:
    m, s = divmod(int(t), 60)
    return f"{m:02d}:{s:02d}"


def character_label(cls: str) -> str:
    """'Vampire' -> 'Ayla' (the in-game name; unknown classes stay as they are)."""
    return display_name(cls)


def label_to_class(label: str) -> str:
    """Inverse of character_label; accepts in-game names ('Ayla', 'ayla'), internal names ('Vampire') and old
    'Vampire (ayla)' labels."""
    label = label.strip()
    if not label:
        return ""
    return class_name(label.split(" (")[0])


def replay_row(r: Replay) -> dict:
    """Display values + sort keys for the replay table."""
    dt = replay_datetime(r)
    lp = r.local_player
    return {
        "date": dt.strftime("%Y-%m-%d %H:%M") if dt else r.name,
        "map": map_display_name(r.map),
        "length": mmss(r.duration),
        "version": r.version,
        "player": lp.name if lp else "-",
        "character": display_name(lp.class_name) if lp else "-",
        "playable": "yes" if playable(r) else "no",
        "_sort": {"date": dt or datetime.min, "length": r.duration, "version": r.version},
    }


REPLAY_COLUMNS = ("date", "map", "length", "version", "player", "character", "playable")


@dataclass
class ReplayFilter:
    player: str = ""            # substring of any player's name
    character: str = ""         # class name or in-game name
    character_anyone: bool = False   # False: the matching/local player played it; True: anyone did
    map: str = ""
    date_from: str = ""         # YYYY-MM-DD
    date_to: str = ""
    version: str = ""           # "" = any
    playable_only: bool = True


def parse_date(s: str) -> date | None:
    s = s.strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise GuiError(f"bad date {s!r} (use YYYY-MM-DD)") from None


def filter_replays(replays: Iterable[Replay], f: ReplayFilter) -> list[Replay]:
    d0, d1 = parse_date(f.date_from), parse_date(f.date_to)
    cls = label_to_class(f.character)
    needle = f.player.strip().lower()
    out = []
    for r in replays:
        if f.playable_only and not playable(r):
            continue
        if f.version and str(r.version) != str(f.version):
            continue
        if f.map and r.map != map_id(f.map):
            continue
        if d0 or d1:
            dt = replay_datetime(r)
            if not dt or (d0 and dt.date() < d0) or (d1 and dt.date() > d1):
                continue
        matching = [p for p in r.players if needle in p.name.lower()] if needle else None
        if needle and not matching:
            continue
        if cls:
            if f.character_anyone:
                pool = r.players
            elif matching is not None:
                pool = matching
            else:
                pool = [r.local_player] if r.local_player else []
            if not any(p.class_name == cls for p in pool):
                continue
        out.append(r)
    return out


def distinct(replays: Iterable[Replay]) -> dict:
    """Values for the filter dropdowns."""
    rs = list(replays)
    return {"maps": sorted({map_display_name(r.map) for r in rs if r.map}),
            "versions": sorted({r.version for r in rs}),
            "classes": sorted({p.class_name for r in rs for p in r.players if p.class_name})}


# ---------------------------------------------------------------- moment search
KINDS = ("multikills", "kills", "deaths", "first_bloods", "killing_sprees")


@dataclass
class MomentQuery:
    kinds: tuple = ("multikills",)
    player: str = ""            # exact player name (resolve_player); "" = recording player / by character
    character: str = ""
    min_kills: int = 2
    window: float = 5.0
    pre: float = 8.0
    post: float = 4.0
    announcements_anyone: bool = False   # first bloods / sprees by anyone, not just the tracked player
    all_players: bool = False


def _event_clip(r: Replay, t: float, who: str, label: str, pre: float, post: float) -> J.Clip:
    start = max(0.0, t - pre)
    end = min(r.duration, t + post) if r.duration else t + post
    return J.Clip(id="", replay=r.name, replay_id=r.replay_id, start=start,
                  duration=max(1, round(end - int(start) + 0.49)), player=who, camera="follow", version=r.version,
                  name=f"{r.name.removeprefix('Replay_')}_{label}_{F._mmss(t)}_{J.safe_filename(who)[:30]}",
                  meta={"time": t, "kills": [t], "label": label, "map": r.map, "player": who})


def announcement_clips(replays: Iterable[Replay], kind: str, q: MomentQuery) -> list[J.Clip]:
    """First bloods / killing sprees (no finder in the package for these)."""
    out = []
    for r in replays:
        tracked = F.resolve_player(r, q.player or None, q.character or None)
        if not q.announcements_anyone and not tracked:
            continue
        if kind == "first_bloods":
            fb = E.first_blood(r)
            events = [fb] if fb else []
            label = "FirstBlood"
        else:
            events = E.killing_sprees(r)
            label = "KillingSpree"
        for t, who in events:
            if not q.announcements_anyone and not E.same_name(who, tracked):
                continue
            p = r.player(who)
            if q.announcements_anyone and q.character and (not p or p.class_name != class_name(q.character)):
                continue
            out.append(_event_clip(r, t, p.name if p else who, label, q.pre, q.post))
    return out


def find_moments(replays: list[Replay], q: MomentQuery, progress: Callable[[int, int], None] | None = None,
                 cancel: threading.Event | None = None) -> list[J.Clip]:
    """Run the package's finders replay by replay (for progress), then give every clip a unique id.
    Non-playable replays are skipped (build 423 can't export them)."""
    rs = [r for r in replays if playable(r)]
    out: list[J.Clip] = []
    player, character = q.player or None, q.character or None
    for i, r in enumerate(rs):
        if cancel is not None and cancel.is_set():
            break
        if q.all_players:
            names = dict.fromkeys(p.name for p in r.players
                                  if (not character or p.class_name == class_name(character))
                                  and (not player or E.same_name(p.name, player)))
            for name in names:
                per_player = MomentQuery(**{**vars(q), "all_players": False, "player": name,
                                            "announcements_anyone": False})
                out.extend(find_moments([r], per_player, cancel=cancel))
            if progress:
                progress(i + 1, len(rs))
            continue
        one = [r]
        for kind in q.kinds:
            if kind == "multikills":
                out += F.multikill_clips(one, player, character, q.min_kills, q.window, q.pre, q.post)
            elif kind == "kills":
                out += F.kill_clips(one, player, character, q.pre, q.post)
            elif kind == "deaths":
                out += F.kill_clips(one, player, character, q.pre, q.post, deaths=True)
            elif kind in ("first_bloods", "killing_sprees"):
                out += announcement_clips(one, kind, q)
            else:
                raise GuiError(f"unknown moment kind {kind}")
        if progress and (i % 20 == 0 or i == len(rs) - 1):
            progress(i + 1, len(rs))
    out.sort(key=lambda c: (c.replay, c.start))
    return renumber(out)


def renumber(clips: list[J.Clip], existing: Iterable[J.Clip] = ()) -> list[J.Clip]:
    """Unique ids (export() keys results on id) and unique output names, also against `existing` clips.
    Finder ids ('0001', restarted by every finder call) are renumbered; other ids (replay names for whole
    matches, '0003o' for stills) are kept when they are still unique."""
    existing = list(existing)
    taken = {c.id for c in existing}
    names = {c.name for c in existing if c.name}
    n = 0
    for c in clips:
        if not c.id or c.id in taken or re.fullmatch(r"(cc)?\d{4}", c.id):
            suffix = "o" if c.camera == "overview" and c.id.endswith("o") else ""
            while True:
                n += 1
                cid = f"{n:04d}{suffix}"
                if cid not in taken:
                    break
            c.id = cid
        taken.add(c.id)
        base = c.name or f"{c.replay}_{c.id}"
        name, k = base, 2
        while name in names:
            name = f"{base}_{k}"; k += 1
        c.name = name
        names.add(name)
    return clips


def kind_label(c: J.Clip) -> str:
    if c.camera == "overview" and c.snapshot is not None:
        return "overview still"
    if c.id == c.replay or c.name.endswith(("_full_" + (c.camera or "follow"))):
        return "whole match"
    m = c.meta
    if m.get("kind") == "closecall":
        return "close call"
    if "label" in m:
        lab = m["label"]
        return f"{lab} kill" if lab in E.MULTI.values() else {"FirstBlood": "first blood",
                                                             "KillingSpree": "killing spree"}.get(lab, lab)
    if "victim" in m:
        return "death" if c.name and "_DeathBy_" in c.name else "kill"
    return "clip"


def moment_row(c: J.Clip) -> dict:
    m = c.meta
    t = m["kills"][0] if m.get("kills") else m.get("time", c.start)
    kind = kind_label(c)
    if kind == "death":
        who = "by " + m.get("killer", "?")
    elif m.get("victims"):
        who = ", ".join(m["victims"])
    elif "victim" in m:
        who = m["victim"]
    else:
        who = ""
    details, sort_extra = "", {}
    if m.get("kind") == "closecall":
        details = closecall_details(m)
        if m.get("killer_class"):
            kind = (m.get("ability_category") or "kill").replace("_", " ")
        sort_extra = {"details": m.get("overkill") if m.get("overkill") is not None else 1e9}
    return {"replay": c.replay.removeprefix("Replay_"), "time": mmss(t), "kind": kind, "victims": who,
            "character": display_name(m.get("killer_class", "")),
            "ability": (m.get("ability") or "").replace("_", " "),
            "hit": m.get("final_hit_damage", ""), "distance": m.get("distance", ""),
            "player": c.player, "camera": c.camera or "", "start": mmss(c.start), "duration": f"{c.duration:g}s",
            "details": details,
            "_sort": {"time": t, "start": c.start, "duration": c.duration, **sort_extra}}


MOMENT_COLUMNS = ("time", "player", "character", "ability", "victims", "hit", "distance",
                  "kind", "replay", "start", "duration", "camera", "details")


def closecall_details(m: dict) -> str:
    """Include the killer's and victim's sampled HP, ability and timing evidence."""
    parts = [", ".join(m.get("kinds") or [])]
    if m.get("overkill") is not None:
        parts.append(f"overkill {m['overkill']:g}" + (" (unreliable)" if m["overkill"] < UNRELIABLE_OVERKILL else ""))
    if m.get("victim_class"):
        parts.append(display_name(m["victim_class"]))
    if m.get("victim_hp_before") is not None:
        parts.append(f"victim {m['victim_hp_before']:g}/{m.get('victim_maxhp') or '?'} HP")
    if m.get("player_hp") is not None:
        parts.append(f"killer {m['player_hp']:g}/{m.get('player_maxhp') or '?'} HP")
    if m.get("ability"):
        suffix = " (inferred)" if m.get("ability_mapping") == "inferred_317" else ""
        parts.insert(0, str(m["ability"]).replace("_", " ") + suffix)
    if m.get("final_hit_damage") is not None:
        parts.append(f"{m['final_hit_damage']} damage")
    if m.get("time") is not None:
        parts.append(f"t={m['time']:.2f}s")
    return " | ".join(p for p in parts if p)


# ---------------------------------------------------------------- close calls (analysis/closecall)
CLOSECALL_KINDS = ("kill", "single", "just_enough", "low_hp_player", "skillshot_kill", "ability_kill")
UNRELIABLE_OVERKILL = -10            # closecall.py: overkill < -10 -> hp_estimate_unreliable
CLOSECALL_SCRIPT = G.BUNDLE / "analysis" / "closecall" / "closecall.py"
FROZEN = bool(getattr(sys, "frozen", False))      # the packaged app (PyInstaller)
CLOSECALL_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "nautsexport" / "closecall"


def closecall_available() -> bool:
    return CLOSECALL_SCRIPT.exists() and hasattr(F, "closecall_clips")


def default_moments_path() -> Path | None:
    p = CLOSECALL_DATA / "moments.json"
    return p if p.exists() else None


def closecall_readable(r: Replay) -> bool:
    return r.version in G.PLAYABLE_VERSIONS


CLOSECALL_TIPS = {
    "kill": "Every recorded player kill, including unknown finishing skills.",
    "single": "Kills that were not part of a double/triple kill.",
    "just_enough": "The final hit did barely more damage than the victim had left (little overkill).",
    "low_hp_player": "Kills made while you (the tracked player) were at 20% health or less.",
    "skillshot_kill": "The recorded kill icon identifies a recognised skillshot such as Evil Eye or Snipe.",
    "ability_kill": "The finishing blow was any ability (also non-aimed ones).",
}


def closecall_command(action: str, cls: str = "", player: str = "", limit: int | None = None,
                      out: str | Path | None = None, replay_file: str | Path | None = None) -> list[str]:
    # the packaged app runs the script through its own .exe (see nauts_gui.main: --closecall)
    cmd = [sys.executable, "--closecall", action] if FROZEN else [sys.executable, "-u", str(CLOSECALL_SCRIPT), action]
    if action == "extract":
        if cls and not replay_file:
            cmd += ["--class", cls]
        if limit:
            cmd += ["--limit", str(int(limit))]
    elif action == "analyze":
        cmd += ["-o", str(out or (CLOSECALL_DATA / "moments.json"))]
    else:
        raise GuiError(f"unknown close-call action {action}")
    if player:
        cmd += ["--player", player]
    if replay_file:
        cmd += ["--replay-file", str(replay_file)]
    return cmd


TEAM_NAMES = {0: "Red", 1: "Blue"}
SCORE_COLUMNS = ("team", "player", "character", "kills", "deaths", "kd", "damage", "taken",
                 "healing", "earned", "skillshots")


def score_row(p):
    row = {k: p.get(k, "—") for k in SCORE_COLUMNS}
    row.update(team=TEAM_NAMES.get(p["team"], "?"), character=display_name(p["character"]),
               player=p["name"] + ("  · bot" if p["bot"] else "  · local" if p["local"] else ""))
    row["kd"] = f"{p['kd']:.2f}" if p.get("kd") is not None else "—"
    if p.get("deaths") == 0 and p.get("kills"):
        row["kd"] = "∞"
    row["_sort"] = {"kd": p["kd"] if p.get("kd") is not None else
                   (float("inf") if row["kd"] == "∞" else -1)}
    for k in ("damage", "taken", "earned", "healing"):
        if k in p:
            row["_sort"][k] = p[k]
            row[k] = f"{p[k]:,}"
    if p.get("feed_only"):
        row["player"] += " *"
    return row


@dataclass
class KillFilter:
    player: str = ""
    character: str = ""
    team: str = ""
    victim: str = ""
    ability: str = ""
    min_hit: float = 0
    min_distance: float = 0
    recorder: bool = False

    def select(self, moments, replays, scope=None):
        cls = label_to_class(self.character)
        name = self.player.strip().casefold()
        victim = self.victim.strip().casefold()
        ability = self.ability.strip().casefold().replace(" ", "_")
        for m in moments:
            if scope is not None and m["replay"] not in scope:
                continue
            killer = m.get("killer", "")
            if name and name != killer.strip().casefold():
                continue
            if self.recorder:
                rep = replays.get(m["replay"])
                if not rep or not rep.local_player or not E.same_name(rep.local_player.name, killer):
                    continue
            if cls and m.get("killer_class") != cls:
                continue
            if self.team and TEAM_NAMES.get(m.get("killer_team")) != self.team:
                continue
            if victim and victim not in m.get("victim", "").casefold():
                continue
            if ability and not any(ability in (m.get(k) or "").casefold() for k in ("ability", "ability_icon")):
                continue
            if (m.get("final_hit_damage") or 0) < self.min_hit or (m.get("distance") or 0) < self.min_distance:
                continue
            yield m


def load_closecall(moments_path: Path, replays_dir: Path, kinds: Iterable[str], include_unreliable: bool = False,
                   pre: float = 6.0, post: float = 3.0, camera: str = "follow", replays_by_name: dict | None = None,
                   player: str = "", existing: Iterable[J.Clip] = (), *, moments=None,
                   filters: KillFilter | None = None, scope=None) -> list[J.Clip]:
    """finders.closecall_clips + the tracked player filled in (the analysis tracks the given player or the one
    who recorded the replay) + optional removal of kills whose HP estimate is unreliable + unique ids."""
    kinds = tuple(kinds)
    if not kinds:
        raise GuiError("tick at least one close-call kind")
    try:
        if moments is None:
            moments = F.read_moments(moments_path)
        selected = (filters or KillFilter()).select(moments, replays_by_name or {}, scope)
        clips = F.moment_clips(selected, replays_dir, kinds, pre, post, camera)
    except (OSError, EOFError, ValueError, KeyError, TypeError) as e:
        raise GuiError(f"cannot read {moments_path}: {e}") from None
    out = []
    by_name = replays_by_name or {}
    for c in clips:
        ok = c.meta.get("overkill")
        if (not include_unreliable and ok is not None and ok < UNRELIABLE_OVERKILL
                and not (set(kinds) & set(c.meta.get("kinds", [])) & {"kill", "skillshot_kill", "ability_kill"})):
            continue
        if not c.player:
            r = by_name.get(c.replay)
            if r is not None:
                p = r.player(player) if player else r.local_player
                c.player = p.name if p else ""
        if c.version is None and c.replay in by_name:
            c.version = by_name[c.replay].version
        out.append(c)
    return renumber(out, existing)


# ---------------------------------------------------------------- background subprocess (closecall.py)
class ProcessRunner:
    """Runs a command, streams its output lines to on_line, calls on_finished(returncode) - from a thread.
    stop() kills the process tree's game instances started from `kill_jobs_dir` and the process itself."""

    def __init__(self, cmd: list[str], on_line=None, on_finished=None, cwd: Path | None = None,
                 kill_jobs_dir: Path | None = None):
        self.cmd, self.cwd, self.kill_jobs_dir = cmd, cwd, kill_jobs_dir
        self.on_line = on_line or (lambda line: None)
        self.on_finished = on_finished or (lambda code: None)
        self.proc: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None
        self.stopped = False
        self.returncode: int | None = None

    def start(self) -> None:
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.proc = subprocess.Popen(self.cmd, cwd=self.cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, env=env, creationflags=0x08000000)
        self.thread = threading.Thread(target=self._pump, name="subprocess", daemon=True)
        self.thread.start()

    def _pump(self) -> None:
        try:
            for raw in self.proc.stdout:
                self.on_line(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
        finally:
            self.proc.stdout.close()
            self.returncode = self.proc.wait()
            self.on_finished(self.returncode)

    def running(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def stop(self) -> list[int]:
        self.stopped = True
        killed = []
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        if self.kill_jobs_dir is not None:
            for pid in matching_pids(list_game_processes(), self.kill_jobs_dir):
                if kill_pid(pid):
                    killed.append(pid)
                    self.on_line(f"stop: killed Awesomenauts.exe pid {pid}")
        return killed


def overview_for(clips: list[J.Clip], existing: Iterable[J.Clip]) -> list[J.Clip]:
    stills = F.overview_stills([c for c in clips if c.camera != "overview"])
    return renumber(stills, existing)


def matches_for(replays: Iterable[Replay], player: str | None, character: str | None,
                existing: Iterable[J.Clip]) -> list[J.Clip]:
    out = []
    for r in replays:
        who = F.resolve_player(r, player or None, character or None) or ""
        out.append(F.match_clip(r, who))
    return renumber(out, existing)


# ---------------------------------------------------------------- settings / presets
@dataclass
class GuiSettings:
    """Everything the export panel shows: Settings fields plus the per-clip overrides the CLI applies."""
    quality: str = "nvenc"
    cq: int = 21
    encoder_flags: str = ""
    fps: int = 60
    resolution: str = "1920x1080"
    camera: str = PER_CLIP
    x: float | None = None
    y: float | None = None
    zoom: float | None = None
    speed: float = 1.0
    flags: dict = field(default_factory=lambda: dict(J.DEFAULT_FLAGS))
    convert: str = "auto"
    crf: int = 21
    output: str = "clips"
    workers: int = 1
    server: bool = False
    snapshot: bool = False
    snapshot_at: float = 1.0
    window: str = ""            # "1280x720": windowed game at that size; "" = Config.txt
    hidden: bool = False        # hide the game window while exporting
    mute: bool = True           # mute the game window's sound while exporting (the videos keep their sound)
    extra: list = field(default_factory=list)    # raw job directives, one per entry ("probe 1")

    @classmethod
    def from_dict(cls, d: dict) -> "GuiSettings":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        s = cls(**known)
        s.flags = {**J.DEFAULT_FLAGS, **(s.flags or {})}
        return s

    def validate(self) -> None:
        if self.quality not in J.QUALITY:
            raise GuiError(f"unknown quality {self.quality}")
        if int(self.fps) not in FPS_CHOICES:
            raise GuiError("fps must be 24, 30 or 60")
        if self.resolution not in RESOLUTIONS:
            raise GuiError(f"resolution must be one of {', '.join(RESOLUTIONS)}")
        if self.camera != PER_CLIP and self.camera not in J.CAMERAS:
            raise GuiError(f"unknown camera {self.camera}")
        if self.camera == "position" and None in (self.x, self.y, self.zoom):
            raise GuiError("camera 'position' needs x, y and zoom")
        if float(self.speed) not in J.SPEEDS:
            raise GuiError(f"speed must be one of {J.SPEEDS}")
        if self.convert not in CONVERT_MODES:
            raise GuiError(f"convert must be one of {CONVERT_MODES}")
        if not 1 <= int(self.workers) <= 3:
            raise GuiError("workers must be 1-3")
        if not str(self.output).strip():
            raise GuiError("choose an output folder")
        if self.window and not re.fullmatch(r"\d{3,4}x\d{3,4}", self.window.strip()):
            raise GuiError("window size must look like 1280x720 (or be empty)")

    def to_settings(self, game: Path | None) -> J.Settings:
        self.validate()
        return J.Settings(fps=int(self.fps), resolution=self.resolution, quality=self.quality, cq=int(self.cq),
                          encoder_flags=self.encoder_flags.strip(),
                          camera="follow" if self.camera == PER_CLIP else self.camera,
                          speed=float(self.speed), flags=dict(self.flags), convert=self.convert, crf=int(self.crf),
                          output=Path(self.output), workers=int(self.workers), server=bool(self.server),
                          game=game, **self.new_options())

    def new_options(self) -> dict:
        """window / hidden / extra, only if this version of jobs.Settings has them."""
        opts = {"window": self.window.strip(), "hidden": bool(self.hidden), "mute": bool(self.mute),
                "extra": [ln.strip() for ln in self.extra if ln.strip() and not ln.strip().startswith("#")]
                + ([f"frame_size {self.zoom:g}"] if self.camera == "frame" and self.zoom else [])}
        return {k: v for k, v in opts.items() if k in J.Settings.__dataclass_fields__}

    def apply_to_clips(self, clips: list[J.Clip]) -> list[J.Clip]:
        """Copies of the clips with the panel's camera / position / snapshot applied (like `export --camera`).
        With camera '(per clip)' each clip keeps its own camera (overview stills stay overview)."""
        out = []
        for c in clips:
            c = copy.deepcopy(c)
            if self.camera != PER_CLIP:
                c.camera = self.camera
            if c.camera == "position":
                c.x, c.y, c.zoom = self.x, self.y, self.zoom
            if self.snapshot and c.snapshot is None:
                c.snapshot = float(self.snapshot_at)
            out.append(c)
        return out


def list_presets(d: Path = PRESETS_DIR) -> list[str]:
    return sorted(p.stem for p in d.glob("*.json")) if d.exists() else []


def save_preset(name: str, s: GuiSettings, d: Path = PRESETS_DIR) -> Path:
    name = J.safe_filename(name.strip())
    if not name:
        raise GuiError("preset name is empty")
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.json"
    p.write_text(json.dumps(asdict(s), indent=1), encoding="utf-8")
    return p


def load_preset(name_or_path: str | Path, d: Path = PRESETS_DIR) -> GuiSettings:
    p = Path(name_or_path)
    if not p.suffix:
        p = d / f"{name_or_path}.json"
    try:
        return GuiSettings.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError) as e:
        raise GuiError(f"cannot read preset {p}: {e}") from None


# ---------------------------------------------------------------- clip lists
def save_clip_list(clips: list[J.Clip], path: Path) -> None:
    J.save_clips(renumber(copy.deepcopy(list(clips))), Path(path))


def load_clip_list(path: Path) -> list[J.Clip]:
    try:
        return J.load_clips(Path(path))
    except (OSError, ValueError, TypeError) as e:
        raise GuiError(f"cannot read clip list {path}: {e}") from None


# ---------------------------------------------------------------- game processes (for cancel)
def list_game_processes(image: str = "Awesomenauts.exe") -> list[tuple[int, str]]:
    """(pid, command line) of every running process named `image` (via PowerShell CIM; stdlib only).
    Returns [] if PowerShell is unavailable or its output can't be read."""
    if not re.fullmatch(r"[\w.\- ]+", image):
        raise ValueError(f"bad image name {image!r}")
    cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
           f"Get-CimInstance Win32_Process -Filter \"Name='{image}'\" | "
           "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, timeout=30, creationflags=0x08000000)   # CREATE_NO_WINDOW
    except (OSError, subprocess.TimeoutExpired):
        return []
    text = r.stdout.decode("utf-8", errors="replace").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            data = [data]
        return [(int(d["ProcessId"]), d.get("CommandLine") or "") for d in data]
    except (ValueError, TypeError, KeyError):
        return []


def matching_pids(procs: Iterable[tuple[int, str]], jobs_dir: Path) -> list[int]:
    """Processes started for this export: `-nautsjob <jobs_dir>\\job_...`. Never matches anything else
    (export servers use -nautsserver; other exports use another _jobs folder)."""
    needle = str(Path(jobs_dir).resolve()).lower().rstrip("\\") + "\\"
    out = []
    for pid, cl in procs:
        low = cl.lower().replace("/", "\\")
        if "-nautsjob" in low and needle in low:
            out.append(pid)
    return out


def kill_pid(pid: int) -> bool:
    try:
        os.kill(pid, 9)                                     # TerminateProcess on Windows
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- export runner
_PROGRESS_OK = re.compile(r"^(\S+): (?!collecting failed)(.+)$")


class ExportRunner:
    """Runs jobs.export() in a thread; parses its log lines into progress; supports cancel.

    on_log(line), on_progress(done, failed, total) and on_finished(results | None, error | None) are called
    from the worker thread - the GUI forwards them through a queue.
    """

    def __init__(self, clips: list[J.Clip], settings: J.Settings, on_log=None, on_progress=None, on_finished=None,
                 export_fn=None, list_procs=None, kill=None):
        self.clips, self.settings = clips, settings
        self.ids = {c.id for c in clips}
        self.on_log = on_log or (lambda line: None)
        self.on_progress = on_progress or (lambda d, f, t: None)
        self.on_finished = on_finished or (lambda res, err: None)
        self.export_fn = export_fn or J.export
        self.list_procs = list_procs or (lambda: list_game_processes())   # looked up at call time
        self.kill = kill or (lambda pid: kill_pid(pid))
        self.done: set[str] = set()
        self.failed: set[str] = set()
        self.dialog: set[str] = set()
        self.files: list[str] = []
        self.cancelled = threading.Event()
        self.killed: list[int] = []
        self.results: dict | None = None
        self.error: str | None = None
        self.thread: threading.Thread | None = None
        self.jobs_dir = (Path(settings.output) / "_jobs").resolve()

    # log callback given to export()
    def _log(self, line: str) -> None:
        line = str(line)
        self.on_log(line)
        cid = line.split(":", 1)[0]
        if cid in self.ids:
            if "FAILED" in line or "collecting failed" in line:
                self.failed.add(cid); self.done.discard(cid)
            elif "WARNING connection dialog" in line:
                self.dialog.add(cid)
            elif _PROGRESS_OK.match(line):
                self.done.add(cid)
                self.files.append(line.split(": ", 1)[1])
            self.on_progress(len(self.done), len(self.failed), len(self.ids))

    def _run(self) -> None:
        try:
            self.results = self.export_fn(self.clips, self.settings, log=self._log)
        except SystemExit as e:
            self.error = str(e.code if e.code is not None else e)
        except Exception as e:                              # noqa: BLE001 - report everything to the GUI
            self.error = f"{type(e).__name__}: {e}"
        finally:
            if self.cancelled.is_set():
                self._sweep()                               # once more after export() returned
            self.on_finished(self.results, self.error)

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="export", daemon=True)
        self.thread.start()

    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def _sweep(self) -> list[int]:
        if self.settings.server:
            return []                                       # never kill export servers
        try:
            procs = self.list_procs()
        except Exception as e:                              # noqa: BLE001 - a failed sweep must not hang the GUI
            self.on_log(f"cancel: could not list game processes: {e}")
            return []
        pids = [p for p in matching_pids(procs, self.jobs_dir) if p not in self.killed]
        for p in pids:
            if self.kill(p):
                self.killed.append(p)
                self.on_log(f"cancel: killed Awesomenauts.exe pid {p}")
        return pids

    def cancel(self) -> None:
        """Stop waiting (export() re-reads settings.timeout every second) and kill the game instances this
        export started. Repeats the sweep while export() is still running (workers start 5 s apart)."""
        if self.cancelled.is_set():
            return
        self.cancelled.set()
        self.settings.timeout = 0
        self.on_log("cancel requested")

        def sweeper():
            while self.running():
                self._sweep()
                time.sleep(2)
        threading.Thread(target=sweeper, name="export-cancel", daemon=True).start()

    def summary(self) -> dict:
        res = self.results or {}
        ok = {k: v for k, v in res.items() if v.get("status") == "ok"}
        bad = {k: v for k, v in res.items() if v.get("status") != "ok"}
        dialog = {k: v for k, v in res.items() if v.get("status") == "dialog"}
        return {"ok": ok, "bad": bad, "dialog": dialog, "error": self.error, "cancelled": self.cancelled.is_set()}

    def redo_clips(self) -> list[J.Clip]:
        """Clips to export again: failed, missing, errors and recorded connection dialogs."""
        bad = set(self.summary()["bad"])
        return [c for c in self.clips if c.id in bad]
