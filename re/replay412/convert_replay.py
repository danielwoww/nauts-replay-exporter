"""Convert Awesomenauts replays recorded by build 412 ("Version 4.7.2") so build 423 ("5.0.1a") plays them.

What differs (found by diffing the two executables' replay readers):
  * Both builds write chunk format version 32 (the 16-bit number at the start of every .b/.c file) and
    their chunk readers are byte-identical, BUT the ReplayFormatSettings for version 32 changed one
    bit width: the player id field (settings+0x38) is 30 bits in build 412 and 64 bits in build 423.
  * That field appears in every .b chunk: once in the chunk header (bit 16) and once in every
    "player" record of the player section.  Nothing else in .b/.c changed.
  * Build 423 still ships Data\\Versions\\*_412.dat and loads them for version="412" replays,
    so Replays.info keeps version="412".
The conversion widens every id field from 30 to 64 bits (sign-extended, as the reader does) and
shifts the rest of the bit stream.  .c files and Chatlog.info are copied unchanged.

Where the id fields are depends on the whole record structure, so their bit positions are taken
from build 423's own parser: extract_offsets.py runs the game's chunk reader on the 412 files
(in a game instance started through the exporter, with the id width patched to 30 bits in memory)
and writes <offsets_dir>/<replay>.json.  This script then rewrites the files (pure Python).

usage:
  python convert_replay.py <src_replay_folder> <offsets.json> <dst_folder> [--replay-id N]
      --replay-id N   also replace replayID in Replays.info (needed when the converted copy
                      sits next to the original in Data\\Replays) and re-compute the summary hash.
  python convert_replay.py --batch <src_replays_dir> <offsets_dir> <dst_dir>
      converts every Replay_* in <src_replays_dir> that has <offsets_dir>/<name>.json
      (keeps folder names and replayIDs).

Never point <dst> at the originals: it writes new folders only.  Replays.info is copied byte for
byte unless --replay-id is given.

Whole workflow (all 412 replays; ~1 min per game start + ~1-2 s per replay):
  python extract_offsets.py --per-instance=30 offsets --all412 "<...>\\Awesomenauts2\\Data\\Replays"
  python convert_replay.py --batch "<...>\\Awesomenauts2\\Data\\Replays" offsets converted_all
  python extract_offsets.py --width=64 offsets_verify --all412 converted_all     (optional check:
      every chunk must report "0 not consumed exactly" with the stock 64-bit width)

Deploying (NOT done/tested in place; tested only as copies under new names and replayIDs):
  1. back up Data\\Replays\\Replays.info (the index) and the original replay folders;
  2. replace an original folder with its converted copy (same folder name and replayID);
  3. remove that folder's <Replay ... filename="..."> entry from the index: on the next reload the
     game re-creates the entry from the folder's Replays.info (observed for the test copies).  The
     existing index entries of 412 replays lack enableSpawnGate="1", so their hash fails and the game
     logs "Corrupt ReplaySummary" for them; whether keeping such an entry matters is untested.
  Replays on workshop map mods (2 of the 412 replays) need that mod; otherwise the game waits forever
  on "waiting for replay data download" (same for the unconverted replay).
"""
import json, os, re, shutil, sys, glob

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nauthash import rehash, check_file  # noqa: E402

OLD_W, NEW_W = 30, 64


def get_bits(data: bytes, pos: int, n: int) -> int:
    """n bits at bit position pos, LSB first (bit i = byte[i//8] >> (i%8))."""
    v = 0
    for i in range(n):
        b = pos + i
        if (data[b >> 3] >> (b & 7)) & 1:
            v |= 1 << i
    return v


def convert_chunk(data: bytes, positions, end_bits: int) -> bytes:
    """positions: bit positions of the 30-bit id fields; end_bits: bits the 412 reader consumes."""
    if get_bits(data, 0, 16) != 32:
        raise ValueError("chunk format version is not 32")
    # the whole chunk as one little-endian integer: bit i of the stream = bit i of the integer
    src = int.from_bytes(data, "little")
    out, outbits, cur = 0, 0, 0

    def take(a, b):
        return (src >> a) & ((1 << (b - a)) - 1)
    for p in sorted(positions):
        if p < cur or p + OLD_W > end_bits:
            raise ValueError(f"bad id position {p}")
        out |= take(cur, p) << outbits
        outbits += p - cur
        v = take(p, p + OLD_W)
        if v & (1 << (OLD_W - 1)):          # the reader sign-extends
            v -= 1 << OLD_W
        out |= (v & ((1 << NEW_W) - 1)) << outbits
        outbits += NEW_W
        cur = p + OLD_W
    out |= take(cur, end_bits) << outbits
    outbits += end_bits - cur
    return out.to_bytes((outbits + 7) // 8, "little")   # padded with zero bits to a whole byte


def convert_replay(src: str, offsets: dict, dst: str, replay_id=None):
    if os.path.exists(dst):
        raise SystemExit(f"{dst} exists; refusing to overwrite")
    info = open(os.path.join(src, "Replays.info"), "rb").read()
    ver = re.search(rb' version="(\d+)"', info).group(1).decode()
    if ver != "412":
        raise SystemExit(f"{src}: version {ver}, only 412 is supported")
    mod = re.search(rb' mapModId="(\d+)"', info)
    if mod and mod.group(1) != b"0":
        print(f"warning: {os.path.basename(src)} uses workshop map mod {mod.group(1).decode()}; the game will "
              "wait for that mod to download ('waiting for replay data download') unless it is installed")
    bfiles = sorted(os.path.basename(f) for f in glob.glob(os.path.join(src, "*.b")))
    missing = [f for f in bfiles if f not in offsets]
    if missing:
        raise SystemExit(f"no offsets for {missing[:3]}...")
    bad = [k for k, o in offsets.items() if o.get("err") or not (o["size"] * 8 - 8 < o["end"] <= o["size"] * 8)]
    if bad:
        raise SystemExit(f"the 423 parser (30-bit ids) did not consume these chunks exactly: {bad[:3]}")
    os.makedirs(dst)
    for f in os.listdir(src):
        sp, dp = os.path.join(src, f), os.path.join(dst, f)
        if f.endswith(".b"):
            o = offsets[f]
            data = open(sp, "rb").read()
            if len(data) != o["size"]:
                raise SystemExit(f"{f}: size differs from the offsets file")
            open(dp, "wb").write(convert_chunk(data, o["pos"], o["end"]))
        elif f == "Replays.info":
            out = info                         # unchanged (byte for byte) unless a new replayID is wanted
            if replay_id is not None:
                if b"<Hash " in out and check_file(out) is False:
                    print(f"warning: the stored hash of {src}\\Replays.info cannot be reproduced by nauthash; "
                          "the re-computed hash after changing replayID may not match the game's")
                out = re.sub(rb' replayID="\d+"', b' replayID="%d"' % int(replay_id), out, count=1)
                if b"<Hash " in out:
                    out = rehash(out)
            open(dp, "wb").write(out)
        elif os.path.isfile(sp):
            shutil.copyfile(sp, dp)


def main(argv):
    if argv and argv[0] == "--batch":
        srcdir, offdir, dstdir = argv[1:4]
        os.makedirs(dstdir, exist_ok=True)
        n = 0
        for src in sorted(glob.glob(os.path.join(srcdir, "Replay_*"))):
            name = os.path.basename(src)
            off = os.path.join(offdir, name + ".json")
            if not os.path.exists(off):
                continue
            convert_replay(src, json.load(open(off)), os.path.join(dstdir, name))
            n += 1
            print("converted", name, flush=True)
        print(n, "replays converted")
        return
    if len(argv) < 3:
        raise SystemExit(__doc__)
    src, off, dst = argv[:3]
    rid = None
    if "--replay-id" in argv:
        rid = argv[argv.index("--replay-id") + 1]
    convert_replay(src, json.load(open(off)), dst, rid)
    print("converted", src, "->", dst)


if __name__ == "__main__":
    main(sys.argv[1:])
