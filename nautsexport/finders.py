"""Build clip lists from replays: multikills, kills, deaths, whole matches, overview stills ..."""
from __future__ import annotations

from typing import Iterable

from . import events as E
from .jobs import Clip
from .replays import Replay, class_name


def resolve_player(replay: Replay, player: str | None = None, character: str | None = None) -> str | None:
    """Name of the player to track in this replay: by name, by character (class), or both.
    With only a character: prefers the local player if they played it, else the only player of that class."""
    cls = class_name(character) if character else None
    if player:
        p = replay.player(player)
        if not p or (cls and p.class_name != cls):
            return None
        return p.name
    if cls:
        lp = replay.local_player
        if lp and lp.class_name == cls:
            return lp.name
        ps = [p for p in replay.players_of_class(cls) if not p.bot]
        return ps[0].name if len(ps) == 1 else None
    lp = replay.local_player
    return lp.name if lp else None


def _stamp(replay: Replay, t: float | None = None) -> str:
    """Clip names start with the replay folder's date; for a merged replay, the date of the part folder that holds
    time t (so clips keep the names they had before the merge)."""
    name = replay.name
    if replay.merge and t is not None:
        from .splits import part_folder_at
        name = part_folder_at(replay.merge, t)
    return name.removeprefix("Replay_")


def _refollow(replay: Replay) -> bool:
    from .splits import is_merge
    return is_merge(replay.merge)


def _mmss(t: float) -> str:
    m, s = divmod(int(t), 60)
    return f"{m:02d}m{s:02d}s"


def multikill_clips(replays: Iterable[Replay], player: str | None = None, character: str | None = None,
                    min_kills: int = 2, window: float = 5.0, pre: float = 8.0, post: float = 4.0,
                    camera: str = "follow") -> list[Clip]:
    clips = []
    for r in replays:
        name = resolve_player(r, player, character)
        if not name:
            continue
        for mk in E.multikills(r, name, window, min_kills):
            start = max(0.0, mk.start - pre)
            end = mk.end + post
            if r.duration > mk.end:     # some Replays.info durations are shorter than the recording
                end = min(r.duration, end)
            clips.append(Clip(
                id=f"{len(clips) + 1:04d}", replay=r.name, replay_id=r.replay_id, start=start,
                duration=round(end - int(start) + 0.49), player=name, camera=camera, version=r.version,
                name=f"{_stamp(r, mk.start)}_{mk.label}Kill_{_mmss(mk.start)}", refollow=_refollow(r),
                meta={"kills": [k.time for k in mk.kills], "victims": [k.victim for k in mk.kills],
                      "label": mk.label, "map": r.map}))
    return clips


def kill_clips(replays: Iterable[Replay], player: str | None = None, character: str | None = None,
               pre: float = 6.0, post: float = 3.0, deaths: bool = False, camera: str = "follow") -> list[Clip]:
    """One clip per kill by the player (or per death with deaths=True)."""
    clips = []
    for r in replays:
        name = resolve_player(r, player, character)
        if not name:
            continue
        for k in (E.deaths_of(r, name) if deaths else E.kills_by(r, name)):
            start = max(0.0, k.time - pre)
            what = f"DeathBy_{k.killer}" if deaths else f"Kill_{k.victim}"
            clips.append(Clip(
                id=f"{len(clips) + 1:04d}", replay=r.name, replay_id=r.replay_id, start=start,
                duration=round(pre + post), player=name, camera=camera, version=r.version,
                name=f"{_stamp(r, k.time)}_{_mmss(k.time)}_{_safe(what)}", refollow=_refollow(r),
                meta={"time": k.time, "killer": k.killer, "victim": k.victim, "map": r.map}))
    return clips


def overview_stills(clips: list[Clip], at: str = "first-kill", length: float = 2.0) -> list[Clip]:
    """Turn clips into short whole-map shots (camera=overview) around their first kill, plus a PNG."""
    out = []
    for c in clips:
        t = c.meta.get("kills", [c.meta.get("time", c.start + c.duration / 2)])[0] if at == "first-kill" else c.start
        start = max(0.0, t - length / 2)
        out.append(Clip(id=c.id + "o", replay=c.replay, replay_id=c.replay_id, start=start, duration=length,
                        version=c.version,
                        camera="overview", name=(c.name or c.id) + "_overview", snapshot=t - int(start),
                        meta=dict(c.meta)))
    return out


def match_clip(replay: Replay, player: str | None = None, camera: str = "follow") -> Clip:
    """The whole match as one video."""
    return Clip(id=replay.name, replay=replay.name, replay_id=replay.replay_id, start=0, version=replay.version,
                duration=round(replay.duration), player=player or "", camera=camera,
                name=f"{_stamp(replay)}_full_{camera}")


def _safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in s)[:40]


def closecall_clips(moments_path, replays_dir, kinds=("just_enough", "low_hp_player", "skillshot_kill"),
                    pre: float = 6.0, post: float = 3.0, camera: str = "follow", player: str = "",
                    include_unreliable: bool = True) -> list[Clip]:
    """Clips from the close-call analysis (analysis/closecall: `closecall.py analyze -o moments.json`).
    kinds: any of kill, single, just_enough, low_hp_player, skillshot_kill, ability_kill, hp_estimate_unreliable.
    Uses the exact death time from the replay data instead of the whole-second kill feed. The camera follows
    `player`, or whoever recorded the replay. Kills whose HP estimate is unreliable (overkill < -10, e.g.
    teammate damage) are flagged in meta["hp_estimate_unreliable"]; include_unreliable=False drops them."""
    return moment_clips(read_moments(moments_path), replays_dir, kinds, pre, post, camera, player, include_unreliable)


def read_moments(moments_path):
    import gzip
    import json
    from pathlib import Path
    path = Path(moments_path)
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            moments = json.load(stream)
    else:
        moments = json.loads(path.read_bytes())
    if not isinstance(moments, list) or not all(isinstance(m, dict) for m in moments):
        raise ValueError("expected a list of kill moments")
    return moments


def moment_clips(moments, replays_dir, kinds, pre=6.0, post=3.0, camera="follow",
                 player="", include_unreliable=True):
    """Build export jobs after filtering a loaded set of kill records."""
    from pathlib import Path
    from .replays import read_replay
    want = set(kinds)
    versions: dict[str, int] = {}
    recorders: dict[str, str] = {}
    clips = []
    for m in moments:
        hit = want & set(m.get("kinds", []))
        if not hit:
            continue
        unreliable = "hp_estimate_unreliable" in m.get("kinds", []) or (
            m.get("overkill") is not None and m["overkill"] < -10)
        if unreliable and not include_unreliable:
            continue
        # Current results already contain both fields. Only open Replays.info
        # for older result files with incomplete clip metadata.
        if (not m.get("version") or not (player or m.get("killer"))) and m["replay"] not in versions:
            r = read_replay(Path(replays_dir) / m["replay"])
            versions[m["replay"]] = r.version if r else 0
            recorders[m["replay"]] = r.local_player.name if r and r.local_player else ""
        t = m["time"] if m.get("time") is not None else m["chat_time"]
        start = max(0.0, t - pre)
        label = "_".join(k for k in ("skillshot_kill", "ability_kill", "just_enough", "low_hp_player", "single", "kill") if k in hit)
        clips.append(Clip(
            id=f"cc{len(clips) + 1:04d}", replay=m["replay"], replay_id=m["replay_id"], start=start,
            duration=round(pre + post), camera=camera, version=m.get("version") or versions.get(m["replay"]) or None,
            player=player or m.get("killer") or recorders[m["replay"]],
            name=f"{_stamp_name(m['replay'])}_{_mmss(t)}_{label}_{_safe(m.get('victim', ''))}",
            meta={**m, "kind": "closecall", "hp_estimate_unreliable": unreliable}))
    return clips


def _stamp_name(replay_folder: str) -> str:
    return replay_folder.removeprefix("Replay_")
