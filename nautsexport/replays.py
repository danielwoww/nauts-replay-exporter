"""Read Awesomenauts replay folders: match info (Replays.info) and the kill feed / chat (Chatlog.info).

A replay folder (Data/Replays/Replay_YYYY_MM_DD_HH_MM_SS/) contains:
  Replays.info        XML: map, game version, duration, replayID, and every player (name, class, team, ...)
  Chatlog.info        XML: kill feed, announcements and chat, each with a time in seconds since replay start
  <steamid>_<from>_<to>.b / .c   the recorded game simulation in 10-second chunks (only the game can play it)

Only the game build that recorded a replay can play it back: the `version` attribute says which.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator

# internal class names (Replays.info) -> (full name, short name), read from the game's own localization
# (NameChar<Class> / NameChar<Class>_Short, build 423)
DISPLAY_NAMES = {
    "Assassin": ("Penny Fox", "Penny"),
    "Bird": ("Vinnie & Spike", "Vinnie & Spike"),
    "Blazer": ("Coco Nebulon", "Coco"),
    "Blinker": ("Nibbs", "Nibbs"),
    "Boizor": ("Max Focus", "Max Focus"),
    "Brute": ("Skølldir", "Skølldir"),
    "Butterfly": ("Genji", "Genji"),
    "Captain": ("Admiral Swiggins", "Swiggins"),
    "Chameleon": ("Leon Chameleon", "Leon"),
    "Commando": ("Ted McPain", "Ted"),
    "Cowboy": ("Sheriff Lonestar", "Lonestar"),
    "Crawler": ("Ksenia", "Ksenia"),
    "Crumple": ("Samuel 'Deadlift' Gaines", "Deadlift"),
    "Dasher": ("Froggy G", "Froggy G"),
    "Ellipto": ("Professor Yoolip", "Yoolip"),
    "Gantlet": ("Qi'Tara", "Qi'Tara"),
    "Gladiator": ("Snork Gunk", "Snork"),
    "Heavy": ("Derpl Zork", "Derpl"),
    "Hunter": ("Raelynn", "Raelynn"),
    "Hyper": ("Chucho Krokk", "Chucho"),
    "Jetter": ("Yuri", "Yuri"),
    "Maw": ("Gnaw", "Gnaw"),
    "Paladin": ("Scoop", "Scoop"),
    "Poacher": ("Smiles", "Smiles"),
    "Rascal": ("Dizzy", "Dizzy"),
    "Shaman": ("Skree", "Skree"),
    "Shifter": ("Ix the Interloper", "Ix"),
    "Spy": ("Sentry X-58", "Sentry"),
    "Summoner": ("Voltar", "Voltar"),
    "Tank": ("Clunk", "Clunk"),
    "Vampire": ("Ayla", "Ayla"),
    "Wakuwaku": ("Commander Rocket", "CMDR Rocket"),
    "Warrior": ("Jimmy and the LUX5000", "Jimmy"),
    "Wozzle": ("Rocco", "Rocco"),
}


def _norm(name: str) -> str:
    return re.sub(r"[^0-9a-zà-ÿø]", "", name.lower())


# every way to type a character -> internal class name: 'ayla', 'Sheriff Lonestar', 'froggyg', 'Vampire', ...
CHARACTERS = {_norm(alias): cls for cls, (full, short) in DISPLAY_NAMES.items() for alias in (cls, full, short)}
CHARACTERS.update({"froggy": "Dasher", "qitara": "Gantlet", "cmdrrocket": "Wakuwaku", "jimmy": "Warrior",
                   "deadlift": "Crumple", "skolldir": "Brute", "vinnie": "Bird", "spike": "Bird"})


# internal map names (Replays.info "map") -> the names the game shows (localization keys Level_<map>)
MAP_NAMES = {
    "Main": "Ribbit IV",
    "Mainnight": "Aiguillon",
    "Multiplayer2": "AI Station 205",
    "Multiplayer3": "AI Station 404",
    "Multiplayer4": "Sorona",
    "Starstorm1": "Starstorm",
}


def map_display_name(map_id: str) -> str:
    """'Main' -> 'Ribbit IV'; unknown (e.g. workshop) maps pass through unchanged."""
    return MAP_NAMES.get(map_id, map_id)


def map_id(name: str) -> str:
    """Inverse of map_display_name; internal names pass through."""
    for k, v in MAP_NAMES.items():
        if name.strip().lower() in (k.lower(), v.lower()):
            return k
    return name


def display_name(cls: str, short: bool = False) -> str:
    """'Vampire' -> 'Ayla'; unknown classes pass through unchanged."""
    names = DISPLAY_NAMES.get(cls)
    return (names[1] if short else names[0]) if names else cls


def class_name(character: str) -> str:
    """'ayla' / 'Ayla' / 'Sheriff Lonestar' -> internal class name; unknown names pass through unchanged."""
    return CHARACTERS.get(_norm(character), character)


@dataclass
class Player:
    name: str
    class_name: str
    team: int
    skin: int
    local: bool          # the player who recorded the replay
    bot: bool
    time_entered: float
    time_left: float


@dataclass
class ChatEntry:
    time: float
    message: str
    team: int
    target: str          # "Game" for kill feed / announcements, else a chat channel
    name: str            # sender for chat messages


@dataclass
class Replay:
    folder: Path
    replay_id: str = ""
    version: int = 0
    version_name: str = ""
    map: str = ""
    duration: float = 0.0
    map_mod_id: str = ""            # non-empty/non-zero: a Steam Workshop map the game must download
    datetime: datetime | None = None
    players: list[Player] = field(default_factory=list)
    merge: dict | None = None        # merged from two recordings of one match (splits.py): its manifest entry
    _chat: list[ChatEntry] | None = None

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def local_player(self) -> Player | None:
        return next((p for p in self.players if p.local), None)

    def player(self, name: str) -> Player | None:
        name = name.strip().lower()
        return next((p for p in self.players if p.name.strip().lower() == name), None)

    def players_of_class(self, cls: str) -> list[Player]:
        return [p for p in self.players if p.class_name == cls]

    @property
    def chat(self) -> list[ChatEntry]:
        if self._chat is None:
            self._chat = read_chatlog(self.folder / "Chatlog.info")
        return self._chat


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def _attr(tag: str, name: str, default: str = "") -> str:
    m = re.search(r'\s%s="([^"]*)"' % re.escape(name), tag)
    return html.unescape(m.group(1)) if m else default


def read_replay(folder: Path) -> Replay | None:
    info = folder / "Replays.info"
    if not info.exists():
        return None
    text = _read(info)
    head = re.search(r"<Replay\s[^>]*>", text)
    if not head:
        return None
    h = head.group(0)
    r = Replay(folder=folder, replay_id=_attr(h, "replayID"), version=int(_attr(h, "version", "0") or 0),
               version_name=_attr(h, "versionName"), map=_attr(h, "map"),
               duration=float(_attr(h, "duration", "0") or 0), map_mod_id=_attr(h, "mapModId"))
    ts = _attr(h, "datetime")
    if ts.isdigit():
        r.datetime = datetime.fromtimestamp(int(ts))
    for c in re.findall(r"<Character\s[^>]*/>", text):
        r.players.append(Player(
            name=_attr(c, "name"), class_name=_attr(c, "className"), team=int(_attr(c, "team", "0") or 0),
            skin=int(_attr(c, "skin", "0") or 0), local=_attr(c, "local") == "1", bot=_attr(c, "isBot") == "1",
            time_entered=float(_attr(c, "timeEntered", "0") or 0), time_left=float(_attr(c, "timeLeft", "0") or 0)))
    from .splits import load_manifest
    r.merge = load_manifest(folder.parent).get(folder.name)
    return r


def read_chatlog(path: Path) -> list[ChatEntry]:
    if not path.exists():
        return []
    out = []
    for e in re.findall(r"<Entry\s[^>]*/>", _read(path)):
        out.append(ChatEntry(time=float(_attr(e, "time", "0") or 0), message=_attr(e, "message"),
                             team=int(_attr(e, "team", "2") or 2), target=_attr(e, "chatTarget"),
                             name=_attr(e, "name")))
    return out


def iter_replays(replays_dir: Path, version=None) -> Iterator[Replay]:
    """All replays in a folder, oldest first; optionally only those whose `version` is (in) `version`.
    The two part folders of a match merged by `repair-splits` are left out (their merged replay is listed)."""
    from .splits import merged_part_folders
    parts = merged_part_folders(replays_dir)
    for d in sorted(replays_dir.glob("Replay_*")):
        if not d.is_dir() or d.name in parts:
            continue
        r = read_replay(d)
        if r and r.map_mod_id not in ("", "0"):
            continue                      # workshop map: the game would wait forever for a download
        if r and (version is None or (r.version in version if hasattr(version, "__contains__") else r.version == version)):
            yield r
