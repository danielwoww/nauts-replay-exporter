"""Matches the game recorded as two replays (disconnect + rejoin), and merging them into one playable replay.

When the recording player disconnects and rejoins (or the game crashes and they rejoin), the game closes the
replay (after a disconnect its last block gets the `_w` end-of-recording suffix) and starts a second replay folder for the rest of the match, with the SAME replayID.
Both parts keep the match clock: part 2's block names, kill feed and player-joined times continue where the match
was. The game finds a replay by its ID, so it always opens one part (in practice part 1) - part 2, usually the
longer one, never plays: loading it shows "no further data for this replay" once part 1 runs out.

The repair merges both parts into ONE new folder with a new, unused replayID: part 1's blocks (its `_w` suffix
dropped), then part 2's. The game then plays it like a replay with a gap (the same shape it writes itself when a
short disconnect does not end the recording). Replays.info: part 1's header (match start), duration = sum of both,
the players of both parts (part 2's joined/left times are recorded-time, shifted by part 1's duration, as in
replays with a gap); the summary hash is re-computed. The original folders are not changed.

Player entities do not carry over a merge: the player exists once per part. The exporter therefore picks the
player to follow only after jumping to the clip (job key refollow=1, set automatically for merged replays).

The merges are listed in Data/Replays/nautsexport_merged.json, so that the finders skip the part folders and
name clips after the part folder they fall in (the same names as before the merge).

Replays without a replay ID: replays recorded before version 4 (3.2.8 = version 317: format 27, `Replay_<from>_<to>
.blockData` / `.continuousData` files) have no replayID, so the game can't be told to open them, although build 423
still plays them. add_replay_id() writes a copy with a new, unused replayID (summary hash re-computed) and lists it
in the same manifest (one part), so they export like any other replay.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import nauthash

MANIFEST = "nautsexport_merged.json"
_BLOCK = re.compile(r"^\d+_([\d.]+)_([\d.]+)(_\w+)?\.[bc]$")
_MAIN_BLOCK = re.compile(r"^(?:\d+|Replay)_([\d.]+)_([\d.]+)(_\w+)?\.(?:b|blockData)$")   # .b, or .blockData (< v4)


@dataclass
class Part:
    folder: str
    replay_id: str
    datetime: int
    duration: float
    start: float          # first block start (match clock)
    end: float            # last block end
    blocks: int
    ends_with_w: bool


def _part(d: Path) -> Part | None:
    info = d / "Replays.info"
    if not info.exists():
        return None
    head = re.search(r"<Replay\s[^>]*>", info.read_text(encoding="utf-8", errors="replace"))
    if not head:
        return None
    a = lambda k: (re.search(r'\s%s="([^"]*)"' % k, head.group(0)) or [None, ""])[1]
    spans = [(float(m[1]), float(m[2]), bool(m[3])) for f in d.iterdir() if (m := _MAIN_BLOCK.match(f.name))]
    if not spans:
        return Part(d.name, a("replayID"), int(a("datetime") or 0), float(a("duration") or 0), 0, 0, 0, False)
    spans.sort()
    return Part(d.name, a("replayID"), int(a("datetime") or 0), float(a("duration") or 0),
                spans[0][0], spans[-1][1], len(spans), spans[-1][2])


def load_manifest(replays_dir: Path) -> dict:
    p = Path(replays_dir) / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def merged_part_folders(replays_dir: Path) -> set[str]:
    return {p["folder"] for m in load_manifest(replays_dir).values() for p in m["parts"]}


def is_merge(entry: dict | None) -> bool:
    """A manifest entry that merged two recordings (not a replay that only got a replay ID)."""
    return bool(entry) and len(entry["parts"]) > 1


def part_folder_at(merge: dict, t: float) -> str:
    """The part folder whose recording contains match time t (the later part if t falls in the gap)."""
    parts = merge["parts"]
    for p in reversed(parts):
        if t >= p["start"] - 0.5:
            return p["folder"]
    return parts[0]["folder"]


@dataclass
class Split:
    replay_id: str
    parts: list[Part]
    problem: str = ""     # why it cannot be merged ("" = mergeable)
    merged: str = ""      # folder of an existing merge


def find_splits(replays_dir: Path) -> list[Split]:
    """Replay IDs used by more than one folder, oldest first, each checked for a merge."""
    replays_dir = Path(replays_dir)
    folders: dict[str, list[Path]] = {}
    for d in sorted(replays_dir.glob("Replay_*")):
        info = d / "Replays.info"
        if info.is_file():
            with open(info, "rb") as f:
                m = re.search(rb'replayID="(\d+)"', f.read(4096))
            if m:
                folders.setdefault(m[1].decode(), []).append(d)
    by_id = {rid: [p for d in ds if (p := _part(d))] for rid, ds in folders.items() if len(ds) > 1}
    done = {tuple(p["folder"] for p in m["parts"]): f for f, m in load_manifest(replays_dir).items()}
    out = []
    for rid, parts in by_id.items():
        if len(parts) < 2:
            continue
        parts.sort(key=lambda p: (p.start, p.datetime))
        s = Split(rid, parts, merged=done.get(tuple(p.folder for p in parts), ""))
        if len(parts) != 2:
            s.problem = f"{len(parts)} folders"
        elif min(p.end - p.start for p in parts) < 1:
            s.problem = "a part is empty (not merged; untested)"
        elif parts[0].start > 0.5:
            s.problem = "the first part does not start at 0:00"
        elif parts[1].start < parts[0].end:
            s.problem = "the parts overlap"
        out.append(s)
    out.sort(key=lambda s: s.parts[0].folder)
    return out


def _free_name(replays_dir: Path, base: str) -> str:
    """base = Replay_YYYY_MM_DD_HH_MM_SS: the first later second that is not a folder yet."""
    from datetime import datetime, timedelta
    t = datetime.strptime(base, "Replay_%Y_%m_%d_%H_%M_%S")
    while True:
        t += timedelta(seconds=1)
        name = t.strftime("Replay_%Y_%m_%d_%H_%M_%S")
        if not (replays_dir / name).exists():
            return name


def _used_ids(replays_dir: Path) -> set[str]:
    ids = set(re.findall(r'replayID="(\d+)"', (replays_dir / "Replays.info").read_text(encoding="utf-8", errors="replace"))
              if (replays_dir / "Replays.info").exists() else [])
    for d in replays_dir.glob("Replay_*"):
        p = _part(d) if d.is_dir() else None
        if p:
            ids.add(p.replay_id)
    return ids


def _free_id(replays_dir: Path, rid: str) -> str:
    """An unused replayID next to rid (steps of 1000 keep the version digits old IDs end with)."""
    used = _used_ids(replays_dir)
    n = int(rid)
    for k in range(1, 100000):
        c = str(n + 1000 * k)
        if c not in used:
            return c
    raise RuntimeError("no free replayID")


def merge(replays_dir: Path, split: Split) -> str:
    """Write the merged folder for a mergeable split and record it in the manifest. Returns the folder name."""
    if split.problem:
        raise ValueError(split.problem)
    replays_dir = Path(replays_dir)
    p1, p2 = split.parts
    d1, d2 = replays_dir / p1.folder, replays_dir / p2.folder
    name, rid = _free_name(replays_dir, p1.folder), _free_id(replays_dir, split.replay_id)
    dst = replays_dir / name
    tmp = replays_dir / (name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    try:
        for f in d1.iterdir():
            if _BLOCK.match(f.name):
                shutil.copyfile(f, tmp / f.name.replace("_w.", "."))
        for f in d2.iterdir():
            if _BLOCK.match(f.name):
                shutil.copyfile(f, tmp / f.name)

        # kill feed + chat: part 1's entries, then part 2's (both on the match clock)
        c1 = (d1 / "Chatlog.info").read_bytes() if (d1 / "Chatlog.info").exists() else b""
        c2 = (d2 / "Chatlog.info").read_bytes()
        nl = b"\r\n" if b"\r\n" in c2 else b"\n"
        i = c2.index(b"<Entries>") + len(b"<Entries>")
        chat = c2[:i] + nl + b"".join(re.findall(rb"[ \t]*<Entry [^>]*/>\r?\n", c1)) + c2[i:].lstrip(b"\r\n")
        (tmp / "Chatlog.info").write_bytes(chat)

        info1, info2 = (d1 / "Replays.info").read_bytes(), (d2 / "Replays.info").read_bytes()
        chars = lambda raw: re.findall(rb"[ \t]*<Character [^>]*/>\r?\n", raw)

        def shift(line: bytes) -> bytes:     # part 2's joined/left times are recorded time: add part 1's
            def f(m):
                v = float(m[2])
                return m[1] + b'"%f"' % (v + p1.duration if v > 0 or m[1].startswith(b"timeEntered") else v)
            return re.sub(rb'(time(?:Entered|Left)=)"([\d.]+)"', f, line)

        out = re.sub(rb'duration="[\d.]+"', b'duration="%f"' % (p1.duration + p2.duration), info1, count=1)
        out = re.sub(rb' replayID="\d+"', b' replayID="%s"' % rid.encode(), out, count=1)
        a = out.index(b"<Characters>") + len(b"<Characters>")
        b = out.index(b"</Characters>")
        b -= len(out[:b]) - len(out[:b].rstrip(b" \t"))
        out = out[:a] + nl + b"".join(chars(info1)) + b"".join(shift(c) for c in chars(info2)) + out[b:]
        if b"<Hash " in out:
            out = nauthash.rehash(out)
        (tmp / "Replays.info").write_bytes(out)
        tmp.rename(dst)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    man = load_manifest(replays_dir)
    man[name] = {"replay_id": rid, "original_replay_id": split.replay_id,
                 "parts": [{"folder": p.folder, "start": p.start, "end": p.end, "duration": p.duration} for p in (p1, p2)]}
    (replays_dir / MANIFEST).write_text(json.dumps(man, indent=1), encoding="utf-8")
    return name


def missing_ids(replays_dir: Path) -> list[Part]:
    """Replays with recorded blocks but no replayID (recorded before version 4) that have no copy with an ID yet."""
    replays_dir = Path(replays_dir)
    done = merged_part_folders(replays_dir) | set(load_manifest(replays_dir))
    out = []
    for d in sorted(replays_dir.glob("Replay_*")):
        if d.name in done or not (d / "Replays.info").is_file():
            continue
        with open(d / "Replays.info", "rb") as f:
            head = f.read(4096)
        if b"replayID=" in head or b"<Replay " not in head:
            continue
        p = _part(d)
        if p and p.blocks:
            out.append(p)
    return out


def add_replay_id(replays_dir: Path, part: Part) -> str:
    """Write a copy of a replay without replayID that has one (and list it in the manifest). Returns the folder."""
    replays_dir = Path(replays_dir)
    src = replays_dir / part.folder
    info = (src / "Replays.info").read_bytes()
    version = int((re.search(rb' version="(\d+)"', info) or [0, b"0"])[1])
    name = _free_name(replays_dir, part.folder)
    rid = _free_id(replays_dir, "%d%03d" % (part.datetime or 1, version % 1000))
    tmp = replays_dir / (name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        shutil.copytree(src, tmp)
        attr = b' replayID="%s"' % rid.encode()           # where newer replays have it: before datetime
        if b' datetime="' in info:
            out = info.replace(b' datetime="', attr + b' datetime="', 1)
        else:
            out = re.sub(rb"(<Replay\s[^>]*?)(\s*/?>)", lambda m: m[1] + attr + m[2], info, count=1)
        if b"<Hash " in out:
            out = nauthash.rehash(out)
        (tmp / "Replays.info").write_bytes(out)
        tmp.rename(replays_dir / name)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    man = load_manifest(replays_dir)
    man[name] = {"replay_id": rid, "original_replay_id": "",
                 "parts": [{"folder": part.folder, "start": part.start, "end": part.end, "duration": part.duration}]}
    (replays_dir / MANIFEST).write_text(json.dumps(man, indent=1), encoding="utf-8")
    return name
