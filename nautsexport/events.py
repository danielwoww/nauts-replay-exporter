"""Turn a replay's kill feed (Chatlog.info, English game text) into events.

The kill feed is recorded from the local player's point of view:
  "You killed X!"                  the local player killed X
  "X killed you!"                  X killed the local player
  "A has killed B!"                anyone else
  "A has made a Double Kill"       multikill announcement - NOT written for the local player's own multikills
  "A got First Blood", "A is on a Killing Spree!", "The Killing Spree of A has ended!", ...
Times are whole seconds since the replay started, which equals the replay timeline used by the exporter.

Across 1,700+ announced multikills, kills <= 5 s apart count as a multikill, so local multikills are
rebuilt from kill times with that window.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .replays import Replay

MULTI = {2: "Double", 3: "Triple", 4: "Quadra", 5: "Penta"}


@dataclass
class Kill:
    time: float
    killer: str
    victim: str


@dataclass
class MultiKill:
    player: str
    kills: list[Kill]

    @property
    def count(self) -> int:
        return len(self.kills)

    @property
    def label(self) -> str:
        return MULTI.get(self.count, f"{self.count}x")

    @property
    def start(self) -> float:
        return self.kills[0].time

    @property
    def end(self) -> float:
        return self.kills[-1].time


def kills(replay: Replay) -> list[Kill]:
    """Every naut kill in the replay, with 'You' resolved to the local player's name."""
    me = replay.local_player.name if replay.local_player else "You"
    out = []
    for e in replay.chat:
        if e.target != "Game":
            continue
        m = re.fullmatch(r"You killed (.+)!", e.message)
        if m:
            out.append(Kill(e.time, me, m.group(1))); continue
        m = re.fullmatch(r"(.+) killed you!", e.message)
        if m:
            out.append(Kill(e.time, m.group(1), me)); continue
        m = re.fullmatch(r"(.+) has killed (.+)!", e.message)
        if m:
            out.append(Kill(e.time, m.group(1), m.group(2)))
    return out


def same_name(a: str, b: str) -> bool:
    # the kill feed sometimes decorates names (e.g. trailing symbols), so compare loosely
    a, b = a.strip().lower(), b.strip().lower()
    return a == b or a.rstrip("ツ ") == b.rstrip("ツ ")


def kills_by(replay: Replay, player: str) -> list[Kill]:
    return [k for k in kills(replay) if same_name(k.killer, player)]


def deaths_of(replay: Replay, player: str) -> list[Kill]:
    return [k for k in kills(replay) if same_name(k.victim, player)]


def multikills(replay: Replay, player: str, window: float = 5.0, min_kills: int = 2) -> list[MultiKill]:
    """Groups of kills by `player` where each kill is at most `window` seconds after the previous one."""
    ks = kills_by(replay, player)
    out, i = [], 0
    while i < len(ks):
        j = i
        while j + 1 < len(ks) and ks[j + 1].time - ks[j].time <= window:
            j += 1
        if j - i + 1 >= min_kills:
            out.append(MultiKill(player, ks[i:j + 1]))
        i = j + 1
    return out


def announcements(replay: Replay, pattern: str) -> list[tuple[float, str]]:
    """Kill-feed lines matching a regex, e.g. r'(.+) got First Blood' -> [(time, 'name'), ...]."""
    out = []
    for e in replay.chat:
        m = re.fullmatch(pattern, e.message)
        if e.target == "Game" and m:
            out.append((e.time, m.group(1) if m.groups() else e.message))
    return out


def first_blood(replay: Replay) -> tuple[float, str] | None:
    a = announcements(replay, r"(.+) got First Blood")
    return a[0] if a else None


def killing_sprees(replay: Replay) -> list[tuple[float, str]]:
    return announcements(replay, r"(.+) is on a Killing Spree!")
