"""Viewer-style highlight discovery and on-demand decoding for offline kill search."""
from __future__ import annotations

import ctypes as ct
from functools import lru_cache

from .blocks import BlockError, _Reader, chunks, parse_continuous
from .combat import analyze_replay, companion_path, extract_replay
from .game import BUNDLE


@lru_cache(maxsize=1)
def native_index():
    """Optional accelerator built with exporter/build_index.bat."""
    try:
        index = ct.CDLL(str(BUNDLE / "exporter" / "replay_index.dll")).replay_index_v1
    except (OSError, AttributeError):
        return None
    ptr = ct.POINTER(ct.c_uint32)
    index.argtypes = (ct.c_char_p, ct.c_size_t, ct.c_uint, ptr, ct.c_uint, ptr)
    index.restype = ct.c_int
    return index


class _Life(dict):
    """Single-analysis view. Every access seeks first, as a block shares one reader."""
    def __init__(self, reader, offsets):
        self.reader = reader
        entry, life, entity, self.hp, self.anim, self.ev, self.fx = offsets
        reader.pos = entity
        self["id"] = reader.entity()
        self.position = reader.pos
        reader.pos = entry
        self["entry_id"] = reader.entity()
        reader.pos = life
        self.update(t0=reader.time(), t1=reader.time(), team=reader.read(2))
        reader.pos = life + 51
        self.update(name=reader.string(), cls=reader.string())
        self.buttons = reader.pos + 1

    def __missing__(self, key):
        r = self.reader
        if key in ("hp", "maxhp"):
            r.pos = self.hp
            self.update(maxhp=r.track(3, 13), hp=r.track(7, 13))
        elif key == "position":
            r.pos = self.position
            self[key] = r.xy()
        elif key == "btn":
            r.pos = self.buttons
            self[key] = [r.track(5, 14) for _ in range(4)] if r.read(1) else [[], [], [], []]
        elif key == "anim":
            r.pos = self.anim
            r.animations(self)
        elif key == "ev":
            r.pos = self.ev
            self[key] = r.damage()
        elif key == "fx":
            r.pos = self.fx
            r.effects(self)
        else:
            raise KeyError(key)
        return self[key]


def _indexed_block(data, version, index):
    reader = _Reader(data)
    events = ct.c_uint32()
    capacity = 32
    while True:
        rows = (ct.c_uint32 * (7 * capacity))()
        count = index(data, len(data), 30 if version == 412 else 64,
                      rows, capacity, ct.byref(events))
        if count != -2:
            break
        capacity *= 2
    if count < 0:
        raise BlockError("invalid or truncated replay index")
    reader.pos = events.value
    block = reader.finish(reader.tail())
    block["recs"] = [_Life(reader, rows[i:i+7]) for i in range(0, 7*count, 7)]
    return block


def _companions(parts):
    for start, end, path in parts:
        block = dict(start=start, end=end, file=path.name)
        try:
            block["continuous"] = parse_continuous(companion_path(path).read_bytes())
        except (OSError, BlockError) as exc:
            block["continuous_error"] = str(exc)
        yield block


def highlight_timeline(folder):
    """Approximate highlights from companion counters alone. Never infer abilities here."""
    parts = chunks(folder)
    if not parts:
        raise BlockError(f"no replay blocks in {folder}")
    previous = {}
    candidates = []
    for block in _companions(parts):
        block["hints"] = []
        if "continuous_error" in block:
            candidates.append(block)
            continue
        # Compare counters by persistent ID across chunks, including respawns.
        for entry in block.pop("continuous")["entries"]:
            for slot, kind in ((3, "kills"), (4, "deaths")):
                key = tuple(entry["id"]), slot
                for at, value in entry["tracks"][slot]:
                    delta = value - previous.get(key, 0)
                    if delta > 0:
                        block["hints"].append(dict(time=round(block["start"] + at, 4), kind=kind,
                                                   entry_id=entry["id"], change=delta))
                    previous[key] = value
        if block["hints"]:
            candidates.append(block)
    return candidates


def combat_data(rep, parts=None):
    """Build a single-use combat view. Lazy track dictionaries stay in this process."""
    index = native_index()
    if index is None:
        return extract_replay(rep)
    if parts is None:
        parts = chunks(rep.folder)
    if not parts:
        raise BlockError(f"no replay blocks in {rep.folder}")
    blocks = list(_companions(parts))
    for block, (_, _, path) in zip(blocks, parts):
        try:
            block.update(_indexed_block(path.read_bytes(), rep.version, index))
        except (OSError, BlockError) as exc:
            raise BlockError(f"{path.name}: {exc}") from exc
    return dict(replay=rep.name, replay_id=rep.replay_id, version=rep.version, blocks=blocks)


def search_replay(rep, parts=None):
    """Return exact moments. Always verify unflagged blocks too, even with missing counters."""
    return analyze_replay(combat_data(rep, parts))
