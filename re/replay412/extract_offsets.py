"""Find the bit positions of the 30-bit player-id fields in build-412 replay chunks (.b files)
by running build 423's own chunk parser (0x7cced0) inside a game instance (Frida, frida/extract.js),
with the id width forced to 30 bits in that instance's memory.

Writes <outdir>/<replayfolder>.json = {chunkfile: {"pos": [bitpos, ...], "end": bits_consumed,
"size": bytes, "ver": chunk_format_version, "err": null}}.  convert_replay.py uses these files.

usage:
  python extract_offsets.py [--width=30] [--per-instance=40] <outdir> <replay_folder> [...]
  python extract_offsets.py [--per-instance=40] <outdir> --all412 <replays_dir>
      (every Replay_* folder in <replays_dir> whose Replays.info has version="412")
Existing <outdir>/<name>.json files are skipped.  --width=64 parses with the stock 423 width
(use it on converted folders to verify them: every chunk must then be consumed exactly).

The game is started through the exporter (C:\\dev\\nauts-replay-exporter, `nautsexport export`) with a
dummy job; it never gets to run the job: its game thread is held inside the per-frame update while
the chunks are parsed, and the instance is killed afterwards (one instance per --per-instance
replays, because parsed chunks are never freed).  Other Awesomenauts processes are not touched.
Speed: roughly 1 minute game start + ~1 s per replay.
"""
import frida, subprocess, sys, time, json, os, glob, re, threading

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORTER = r"C:\dev\nauts-replay-exporter"
DUMMY_REPLAY = ("Replay_2026_10_26_19_12_10", "109775242425076161")   # any replay the game can find


def pids():
    o = subprocess.run(["tasklist", "/fi", "imagename eq Awesomenauts.exe", "/fo", "csv", "/nh"],
                       capture_output=True, text=True).stdout
    return {int(l.split('","')[1]) for l in o.splitlines() if l.startswith('"Awesomenauts')}


def start_instance():
    dummy = os.path.join(HERE, "_dummy_clip.json")
    json.dump([{"id": "dummy", "replay": DUMMY_REPLAY[0], "replay_id": DUMMY_REPLAY[1],
                "start": 30, "duration": 1, "camera": "auto"}], open(dummy, "w"))
    before = pids()
    proc = subprocess.Popen([sys.executable, "-m", "nautsexport", "export", dummy, "-o", os.path.join(HERE, "_dummy_out"),
                             "--convert", "none", "--resolution", "640x360"], cwd=EXPORTER,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid = None
    for _ in range(1200):
        new = pids() - before
        if new:
            pid = new.pop(); break
        time.sleep(0.1)
    if pid is None:
        proc.kill(); raise SystemExit("game did not start")
    time.sleep(1)
    sess = None
    for _ in range(10):
        try:
            sess = frida.attach(pid); break
        except Exception as e:
            print("attach retry", e, flush=True); time.sleep(2)
    if sess is None:
        raise SystemExit("could not attach")
    sc = sess.create_script(open(os.path.join(HERE, "frida", "extract.js")).read())
    box = {"res": None}
    ev = threading.Event()

    def on(msg, data):
        p = msg.get("payload", msg)
        if isinstance(p, dict) and p.get("t") == "res":
            box["res"] = p["res"]; ev.set()
        elif isinstance(p, dict) and p.get("t") in ("ready", "waiting", "got", "prog"):
            pass
        else:
            print("msg", str(p)[:300], flush=True)
    sc.on("message", on)
    sc.load()
    return proc, pid, sc, box, ev


def stop_instance(proc, pid, sc):
    try:
        sc.post({"type": "op", "done": True})
    except Exception:
        pass
    time.sleep(0.5)
    subprocess.run(["taskkill", "/f", "/pid", str(pid)], capture_output=True)
    proc.wait()


def run(outdir, folders, width=30, per_instance=40):
    os.makedirs(outdir, exist_ok=True)
    todo = [f for f in folders if not os.path.exists(os.path.join(outdir, os.path.basename(f.rstrip("\\/")) + ".json"))]
    print(f"{len(todo)} replays to do ({len(folders) - len(todo)} already done)", flush=True)
    done = 0
    while done < len(todo):
        batch = todo[done:done + per_instance]
        proc, pid, sc, box, ev = start_instance()
        try:
            for folder in batch:
                name = os.path.basename(folder.rstrip("\\/"))
                info = open(os.path.join(folder, "Replays.info"), "rb").read()
                ver = int(re.search(rb' version="(\d+)"', info).group(1))
                items = [{"key": os.path.basename(f), "version": ver, "data": open(f, "rb").read().hex()}
                         for f in sorted(glob.glob(os.path.join(folder, "*.b")))]
                ev.clear()
                sc.post({"type": "op", "items": items, "width": width})
                if not ev.wait(900):
                    raise SystemExit("timeout waiting for game")
                res = {r["key"]: {"pos": r["pos"], "end": r["end"], "size": r["size"], "ver": r["ver"], "err": r["err"]}
                       for r in box["res"]}
                bad = sum(1 for v in res.values() if v["err"] or not (v["size"] * 8 - 8 < v["end"] <= v["size"] * 8))
                json.dump(res, open(os.path.join(outdir, name + ".json"), "w"))
                done += 1
                print(f"[{done}/{len(todo)}] {name}: {len(res)} chunks, {bad} not consumed exactly", flush=True)
        finally:
            stop_instance(proc, pid, sc)


def main(argv):
    width, per = 30, 40
    while argv and argv[0].startswith("--") and argv[0] != "--all412":
        k, _, v = argv.pop(0).partition("=")
        if k == "--width": width = int(v)
        elif k == "--per-instance": per = int(v)
        else: raise SystemExit(__doc__)
    if not argv:
        raise SystemExit(__doc__)
    outdir = argv[0]
    if len(argv) >= 3 and argv[1] == "--all412":
        folders = []
        for f in sorted(glob.glob(os.path.join(argv[2], "Replay_*"))):
            try:
                info = open(os.path.join(f, "Replays.info"), "rb").read()
            except OSError:
                continue
            if b' version="412"' in info:
                folders.append(f)
    else:
        folders = [f.strip() for f in argv[1:]]
    run(outdir, folders, width, per)


if __name__ == "__main__":
    main(sys.argv[1:])
