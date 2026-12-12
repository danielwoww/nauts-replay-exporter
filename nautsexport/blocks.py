"""Offline Awesomenauts replay block reader. Formats 27 and 32, least significant bit first."""
from __future__ import annotations

import re
import struct
from pathlib import Path


def _float32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


# The viewer uses single precision after both division and multiplication.
_TIMES = tuple(round(_float32(_float32(i / 511) * 10.5), 4) for i in range(512))


class BlockError(ValueError):
    """Unsupported or incomplete binary replay block."""


class _Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.fmt = self.read(16)
        if self.fmt not in (27, 32):
            raise BlockError(f"unsupported block format {self.fmt}")

    def read(self, width):
        pos = self.pos
        self.pos += width
        if self.pos > len(self.data) * 8:
            raise BlockError(f"unexpected end at bit {pos} reading {width} bits")
        offset = pos >> 3
        word = int.from_bytes(self.data[offset:(self.pos + 7) >> 3], "little")
        return (word >> (pos & 7)) & ((1 << width) - 1)

    def signed(self, width):
        v = self.read(width)
        return v - (1 << width) if v >> (width - 1) else v

    def string(self):
        raw = bytearray()
        while (v := self.read(8)):
            raw.append(v)
        return raw.decode("utf-8", "replace")

    def time(self):
        return _TIMES[self.read(9)]

    def number(self, bits, lo=0, hi=1):
        v = self.read(bits)
        step = (hi - lo) / ((1 << bits) - 1)
        result = lo + step * v
        return 0 if abs(result) < step else round(result, 5)

    def entity(self):
        dynamic = self.read(1)
        return [self.read(8 if dynamic else 18), dynamic, self.signed(5)]

    def track(self, count_bits, bits, *limits):
        if not self.read(1):
            return []
        return [[self.time(), self.number(bits, *limits) if limits else self.read(bits)]
                for _ in range(self.read(count_bits))]

    def switches(self, bits):
        return [self.read(1), [self.time() for _ in range(self.read(bits))]]

    def xy(self, relative=False, count=7, bits=13):
        if not self.read(1):
            return []
        if relative:
            return [[self.time(), self.number(10, -.5, .5), self.number(10, -.5, .5)]
                    for _ in range(self.read(9))]
        return [[self.time(), self.number(bits, -10, 20), self.number(bits, -10, 30)]
                for _ in range(self.read(count))]

    def attachment(self):
        state = self.switches(2)
        if not any(state):
            return [state]
        return [state, self.read(12), self.number(5, -.008, .02), self.number(7, 0, .5),
                self.track(2, 5, 0, .15), self.track(5, 7, 0, 1)]

    def effect(self):
        start, end, key = self.time(), self.time(), self.read(14)
        flag, phase = self.read(1), self.number(7)
        scale = self.number(6, .5, 2.5) if self.read(1) else 1
        values = self.track(4, 7, 0, 3)
        team, depth = self.read(2), self.number(11, -.01, .01)
        flags = [self.read(1), self.read(1)]
        if not flags[1]:
            flags.append(self.read(1))
        return [start, end, key], [flag, phase, scale, values, team, depth, flags,
                                   self.xy(True), self.track(8, 7, 0, 360)]

    def life(self):
        u = self.read
        r = dict(t0=self.time(), t1=self.time(), team=u(2), side=u(1), flags=u(4),
                 params=[self.number(5, -.008, .02), self.number(7, 0, .5),
                         self.number(6, 0, 1.5), self.number(8, -.1, .21)],
                 name=self.string(), cls=self.string(), flag=u(1))
        if u(1):
            r["btn"] = [self.track(5, 14) for _ in range(4)]
            r["skill_tracks"] = [self.track(5, 8, 0, 20) for _ in range(3)]
            r["skill_tracks"] += [self.track(5, 7, 0, 1) for _ in range(3)]
            r["skill_tracks"] += [[[self.time(), self.signed(5)] for _ in range(u(5))]
                                  if u(1) else [] for _ in range(3)]
        else:
            r["btn"] = [[], [], [], []]
        r.update(indices=[u(3), u(3)], id=self.entity(), position=self.xy(),
                 angle=self.track(4 if self.fmt == 27 else 8, 7, 0, 360),
                 states=[self.switches(b) for b in (6, 2, 2, 4, 4, 4, 5, 4, 5, 1)],
                 maxhp=self.track(3, 13), hp=self.track(7, 13), stat=self.track(6, 5, 0, 1000),
                 attachments=[self.attachment() for _ in range(u(3))])
        self.animations(r)
        r["ev"] = self.damage()
        self.effects(r)
        r["overlays"] = [[u(4), self.time(), self.time(), self.track(2, 14), self.track(2, 14),
                          u(2), u(2)] for _ in range(u(2))]
        r["effects2"] = [[self.time(), self.time(), u(14), self.number(7), u(1),
                          self.track(7, 9, -.2, .4)] for _ in range(u(4 if self.fmt == 27 else 6))]
        return r

    def animations(self, r):
        u = self.read
        r["anim"], r["anim_params"] = [], []
        for _ in range(u(7)):
            t, key, flag, phase = self.time(), u(14), u(1), round(u(7) / 127, 4)
            speed = self.number(7, 0, 2.5) if u(1) else 1
            index = u(6) if u(1) else 0
            r["anim"].append([t, key, phase])
            r["anim_params"].append([flag, speed, index])

    def damage(self):
        u = self.read
        return [[self.time(), u(12), u(12), u(3), self.entity(), self.entity()]
                for _ in range(u(10))]

    def effects(self, r):
        u = self.read
        r["fx"], r["fx_params"] = [], []
        for _ in range(u(7)):
            fx, params = self.effect()
            r["fx"].append(fx)
            r["fx_params"].append(params)

    def players(self, id_bits):
        u = self.read
        result = dict(format=self.fmt)
        if self.fmt == 32:
            result.update(owner=u(id_bits), start_clock=self.number(24, 0, 18000),
                          end_clock=self.number(24, 0, 18000))
        result.update(clock=self.number(20, 0, 5400),
                      flag=u(1), team=u(2), team_tracks=[self.track(c, b)
                      for c, b in ((2, 5), (4, 14), (2, 14)) * 2], entries=[], recs=[])
        for _ in range(u(16)):
            entry = dict(t0=self.time(), t1=self.time(), player_id=u(id_bits) if self.fmt == 32 else None,
                         account_id=u(64) if self.fmt == 32 and u(1) else None, id=self.entity(),
                         track=self.track(4, 10, 0, 120))
            result["entries"].append(entry)
            for _ in range(u(4)):
                life = self.life()
                life["entry"] = len(result["entries"]) - 1
                result["recs"].append(life)
        return result


    def structure(self, timed):
        obj = dict(t0=self.time(), t1=self.time()) if timed else {}
        obj.update(id=self.entity(), team=self.read(2), base=self.number(8, 0, 30000),
                   values=self.track(8, 7, 0, 30000), fraction=self.track(8, 4, 0, 1),
                   x=self.number(13, -10, 20), y=self.number(13, -10, 30),
                   scale=self.number(8, 0, 1.5), anim=self.track(3, 14))
        if timed:
            obj.update(angle=self.track(8, 7, 0, 360), state=self.switches(4),
                       size=self.number(6, 0, 1.5), extra=self.track(5, 14))
        return obj

    def world(self):
        u, t, n, tr = self.read, self.time, self.number, self.track
        out = {}
        out["objects"] = [self.structure(True) for _ in range(u(6))]
        out["bases"] = [self.structure(False) for _ in range(u(3))]
        out["links"] = [[t(), t(), u(2), n(8, -.1, .21), [u(14) for _ in range(u(4) if self.fmt == 32 else 1)],
                         u(14), u(14), self.xy(count=5), self.xy(count=5)] for _ in range(u(5))]
        out["paths"] = [[[self.xy(count=10, bits=16) for _ in range(u(7))], tr(7, 3), u(2),
                         tr(5, 14), tr(5, 5, 0, 1), n(11, -.11, .22), n(4, 0, 2), n(4),
                         tr(5, 14), tr(5, 14)] for _ in range(u(6))]
        out["world_fx"] = [dict(t0=t(), t1=t(), key=u(14), phase=n(7), flag=u(1), team=u(2),
                                scale=n(10, 0, 2) if u(1) else 1, depth=n(16, -15, 31),
                                flip=u(1), position=self.xy(), angle=tr(8, 6, 0, 360),
                                state=self.switches(2), extra=tr(3, 2)) for _ in range(u(10))]
        out["sprites"] = [[t(), t(), u(14), n(10, 0, 2) if u(1) else 1, n(16, -15, 31),
                           self.xy(), tr(8, 6, 0, 360), self.switches(2), u(3), n(10, 0, 2),
                           n(10, 0, 2), *[n(12, 0, 40) for _ in range(4)], u(2)] for _ in range(u(10))]
        out["markers"] = [[t(), t(), u(14), u(2), n(5, 0, 2), n(5, 0, 2), n(4, -100, 10),
                           self.xy(count=4, bits=8), tr(4, 6, 0, 360), u(1)] for _ in range(u(4))]
        out["map_tracks"] = [[self.string(), tr(7, 4, 0, .5)] for _ in range(u(8))]
        out["map_states"] = [[self.string(), self.switches(5)] for _ in range(u(4))]
        out["signals"] = [[t(), t(), n(7, 0, 10), u(12), u(13 if self.fmt == 27 else 14), self.xy(count=5, bits=8),
                           tr(5, 6, 0, 1), u(1)] for _ in range(u(8))]
        out["labels"] = [[t(), t(), self.xy(count=5, bits=8), self.string()] for _ in range(u(4))]
        out.update(self.tail())
        return out

    def tail(self):
        u, t, n = self.read, self.time, self.number
        out = {}
        out["events"] = [dict(time=t(), type=u(6), subtype=u(3), flag=u(1), source=self.entity(),
                              target=self.entity(), flags=u(3), team=u(2), key=u(14)) for _ in range(u(5))]
        out["beams"] = [[t(), t(), u(2), u(14), u(14), self.xy(count=5), self.xy(count=5),
                         n(6)] for _ in range(u(10))]
        return out

    def finish(self, result):
        result["consumed"] = f"{self.pos}/{len(self.data)*8}"
        if len(self.data)*8 - self.pos >= 8:
            raise BlockError(f"unread bits: {result['consumed']}")
        return result


def parse_block(data: bytes, version: int) -> dict:
    """Decode one complete .b or .blockData file. All track times are block-relative."""
    reader = _Reader(data)
    result = reader.players(30 if version == 412 else 64)
    result["player_bits"] = reader.pos
    result.update(reader.world())
    return reader.finish(result)


def parse_continuous(data: bytes) -> dict:
    """Decode the companion .c or .continuousData file. IDs refer to block entries."""
    reader = _Reader(data)
    entries = []
    widths = ((6, 13), (6, 13), (5, 13), (3, 7), (2, 7), (6, 10), (2, 3), (5, 12))
    for _ in range(reader.read(16)):
        entries.append(dict(id=reader.entity(), tracks=[reader.track(*w) for w in widths],
                            team=reader.read(2), extra=reader.track(2, 10),
                            fields=[reader.track(1, 22) for _ in range(4)],
                            times=[reader.number(12, 0, 4091) for _ in range(reader.read(6))]))
    return reader.finish(dict(format=reader.fmt, entries=entries))


_BLOCK = re.compile(r"(?:\d+|Replay)_(\d+(?:\.\d+)?)_(\d+(?:\.\d+)?)(?:_\w+)?\.(?:b|blockData)")


def chunks(folder: Path, names=None):
    """(start, end, path) sorted by the replay clock, including the final _w block."""
    if names is None:
        names = (p.name for p in folder.iterdir())
    return sorted((float(m[1]), float(m[2]), folder / name) for name in names
                  if (m := _BLOCK.fullmatch(name)))
