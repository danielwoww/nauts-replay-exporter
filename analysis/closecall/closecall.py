"""Offline replay extraction and kill search. See README.md for examples and field meanings."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nautsexport import game as G
from nautsexport.blocks import BlockError, chunks
from nautsexport.combat import analyze_replay, extract_replay
from nautsexport.events import same_name
from nautsexport.highlights import highlight_timeline, native_index, search_replay
from nautsexport.replays import class_name, iter_replays, read_replay
from nautsexport.scoreboard import match_report

DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "nautsexport" / "closecall" / "binary-v1"


def select(args):
    names = list(args.replay or [])
    if args.replay_file:
        names.extend(line.strip() for line in args.replay_file.read_text(encoding="utf-8-sig").splitlines()
                     if line.strip())
    if names or args.replay_file:
        for name in dict.fromkeys(names):
            if Path(name).name != name or name == "..":
                raise SystemExit(f"expected a replay folder name: {name}")
            rep = read_replay(args.replays_dir / name)
            if rep is None:
                raise SystemExit(f"cannot read {name}/Replays.info")
            yield rep
    else:
        for rep in iter_replays(args.replays_dir, version=G.PLAYABLE_VERSIONS):
            if args.cls:
                p = rep.player(args.player) if args.player else rep.local_player
                if not p or p.class_name != class_name(args.cls):
                    continue
            yield rep


def _write(path, data, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        if path.suffix == ".gz":
            with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=1) as stream:
                stream.write(json.dumps(data, separators=(",", ":")))
        elif compact:
            tmp.write_bytes(json.dumps(data, separators=(",", ":")).encode())
        else:
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _inventory(rep):
    # Windows provides sizes and timestamps in the directory enumeration.
    files = []
    with os.scandir(rep.folder) as entries:
        for entry in entries:
            if entry.name == "Replays.info" or entry.name.endswith((".b", ".c", ".blockData", ".continuousData")):
                stat = entry.stat()
                files.append((entry.name, stat.st_size, stat.st_mtime_ns))
    identity = [str(rep.folder.resolve()), rep.replay_id, rep.version, sorted(files)]
    stamp = hashlib.blake2b(json.dumps(identity).encode(), digest_size=16).hexdigest()
    return stamp, files


def record(rep, args, stamp=None):
    path = args.data_dir / (rep.name + ".json.gz")
    if stamp is None:
        stamp, _ = _inventory(rep)
    if path.exists() and not args.force:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                data = json.load(stream)
            if data.get("stamp") == stamp and data.get("blocks"):
                return data
        except (OSError, EOFError, ValueError, AttributeError):
            pass
    data = extract_replay(rep)
    data["stamp"] = stamp
    _write(path, data)
    return data


def _prepare(rep, args, pool):
    """Cache all killers before applying search filters. Bump v1 when analysis changes."""
    path = args.data_dir / (rep.name + ".moments-v1.json")
    stamp, files = _inventory(rep)
    if not args.force:
        try:
            cache = json.loads(path.read_bytes())
            if (cache.get("stamp") == stamp and isinstance(cache.get("moments"), list)
                    and isinstance(cache.get("count"), int)):
                return lambda: (cache["moments"], cache["count"])
        except (OSError, ValueError, AttributeError):
            pass
    parts = chunks(rep.folder, (name for name, _, _ in files))
    if not parts:
        raise BlockError("no replay blocks")
    future = pool.submit(search_replay, rep, parts) if pool else None

    def finish():
        if future:
            moments = future.result()
        elif native_index() is None:
            moments = analyze_replay(record(rep, args, stamp))
        else:
            moments = search_replay(rep, parts)
        _write(path, dict(stamp=stamp, count=len(parts), moments=moments), compact=True)
        return moments, len(parts)

    return finish


def _results(reps, args):
    """Keep the original order and limit queued work. Cache hits never launch a worker."""
    # Windows worker startup costs as much as several short replays.
    jobs = min(args.jobs, len(reps)) if args.cmd == "analyze" and native_index() and len(reps) >= 6 else 1
    batch = jobs * 2 if jobs > 1 else 1
    with (ProcessPoolExecutor(jobs) if jobs > 1 else nullcontext()) as pool:
        for offset in range(0, len(reps), batch):
            pending = []
            for rep in reps[offset:offset + batch]:
                start = time.perf_counter()
                try:
                    if args.cmd == "extract":
                        finish = lambda rep=rep: ([], len(record(rep, args)["blocks"]))
                    else:
                        finish = _prepare(rep, args, pool)
                except (OSError, BlockError) as exc:
                    finish = lambda error=exc: error
                pending.append((rep, start, finish))
            for rep, start, finish in pending:
                try:
                    result = finish()
                except (OSError, BlockError) as exc:
                    result = exc
                yield rep, start, result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for action in ("extract", "analyze"):
        p = sub.add_parser(action)
        p.add_argument("--replays-dir", type=Path, help="directory containing replay folders")
        p.add_argument("--data-dir", type=Path, default=DATA, help="moment and record cache directory")
        p.add_argument("--player", default="")
        p.add_argument("--class", dest="cls", default="", help="character filter for library scans")
        p.add_argument("--limit", type=int)
        p.add_argument("--replay", nargs="+")
        p.add_argument("--replay-file", type=Path, help="one replay folder name per line")
        p.add_argument("--force", action="store_true", help="ignore the cache")
    p.add_argument("--all-players", action="store_true", help="include every player's kills")
    p.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1),
                   help="maximum parallel replay readers (default up to 4, use 1 for serial)")
    p.add_argument("--skillshots", action="store_true", help="only recorded skillshot finishers")
    p.add_argument("-o", type=Path, default=Path("moments.json"))
    timeline = sub.add_parser("timeline", help="approximate highlight blocks using companion counters only")
    timeline.add_argument("folder", type=Path)
    timeline.add_argument("-o", type=Path, required=True)
    report = sub.add_parser("match", help="write roster, scores, winner and all recorded player kills")
    report.add_argument("folder", type=Path)
    report.add_argument("-o", type=Path, required=True)
    dump = sub.add_parser("dump", help="write all decoded tracks for one replay, including .c data")
    dump.add_argument("folder", type=Path)
    dump.add_argument("-o", type=Path, required=True, help="output .json or .json.gz")
    args = ap.parse_args(argv)
    if args.cmd == "timeline":
        _write(args.o, highlight_timeline(args.folder))
        return
    if args.cmd in ("dump", "match"):
        rep = read_replay(args.folder)
        if not rep:
            ap.error(f"cannot read {args.folder}/Replays.info")
        _write(args.o, match_report(rep) if args.cmd == "match" else extract_replay(rep, full=True))
        return
    if args.cmd == "analyze" and args.all_players and args.player:
        ap.error("choose either --player or --all-players")
    if args.replays_dir is None:
        args.replays_dir = G.replays_dir(G.game_dir())
    if not args.replays_dir.is_dir():
        ap.error(f"missing replay directory: {args.replays_dir}")
    if args.cmd == "analyze" and not 1 <= args.jobs <= 61:
        ap.error("--jobs must be between 1 and 61")
    if args.limit is not None and args.limit < 0:
        ap.error("--limit cannot be negative")
    reps = list(islice(select(args), args.limit))
    out = []
    failures = 0
    for i, (rep, start, result) in enumerate(_results(reps, args), 1):
        if isinstance(result, Exception):
            failures += 1
            print(f"{rep.name}: skipped ({result})", flush=True)
            continue
        moments, count = result
        if args.cmd == "analyze":
            player = args.player or (rep.local_player.name if rep.local_player else None)
            out.extend(m for m in moments if (args.all_players or (player and same_name(m["killer"], player)))
                       and (not args.skillshots or "skillshot_kill" in m["kinds"]))
        print(f"{i}/{len(reps)} {rep.name}: {count} blocks, {time.perf_counter()-start:.2f}s", flush=True)
    if failures and failures == len(reps):
        raise SystemExit("no replays could be decoded")
    if args.cmd == "analyze":
        _write(args.o, out)
        print(f"{len(out)} kills -> {args.o}")
    if failures:
        print(f"Warning: {failures} replay(s) skipped. See log for details.", flush=True)


if __name__ == "__main__":
    main()
