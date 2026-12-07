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


def _stamp(replay: Replay) -> str:
    return replay.name.removeprefix("Replay_")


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
            end = min(r.duration, mk.end + post)
            clips.append(Clip(
                id=f"{len(clips) + 1:04d}", replay=r.name, replay_id=r.replay_id, start=start,
                duration=round(end - int(start) + 0.49), player=name, camera=camera, version=r.version,
                name=f"{_stamp(r)}_{mk.label}Kill_{_mmss(mk.start)}",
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
                name=f"{_stamp(r)}_{_mmss(k.time)}_{_safe(what)}",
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
