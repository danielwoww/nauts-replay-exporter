"""Close-call kill finder for Awesomenauts replays (build 423).

  python closecall.py extract [--player NAME] [--class Vampire] [--limit N] [--replay FOLDER ...]
        Runs the game's own replay-block parser on every .b chunk of the matching replays (inside one
        held game instance, no playback, no video) and saves per-character records to data/<replay>.json.
  python closecall.py analyze [--player NAME] [-o moments.json]
        Turns data/*.json + Chatlog.info into a list of moments (single kills, low-overkill kills,
        low-HP kills, ability kills).

Without --player, the player who recorded each replay is used. Needs `pip install frida` (extract only).
See README.md in this folder for how it works and the meaning of the record fields.
"""
from __future__ import annotations
import argparse, json, os, re, sys, time, threading, queue, subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))           # repo root
from nautsexport import jobs, game as G
from nautsexport.replays import iter_replays, read_replay
from nautsexport.events import kills, same_name

REPLAYS = G.replays_dir(G.game_dir(None))
DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "nautsexport" / "closecall"   # per-replay records
CHUNK_RE = re.compile(r"^(\d+)_([\d.]+)_([\d.]+)(_w)?\.b$")


# ------------------------------------------------------------------ extraction (game instance)
GAME_ARGS: list[str] = []      # window switches for the game instances (set by cmd_extract)


class Instance:
    """One game instance started with a dummy exporter job; its game thread is held by extract_cc.js.
    By default it runs in a small window in the screen corner behind other windows (--window / --show)."""
    def __init__(self):
        import frida
        gdir = G.game_dir(None)
        if not G.exporter_installed(gdir):
            raise SystemExit("exporter DLL not installed in the game folder")
        d = HERE / "runs" / "_extract"; d.mkdir(parents=True, exist_ok=True)
        any_replay = next(r for r in iter_replays(REPLAYS, version=range(414, 424)) if r.replay_id)
        clip = jobs.Clip(id="dummy", replay=any_replay.name, replay_id=any_replay.replay_id,
                         start=30, duration=1, camera="auto")     # just to start a game instance
        job = d / "job.txt"
        jobs.write_job(job, [clip], jobs.Settings(quality="mpeg-low", resolution="640x360"))
        self.proc = jobs.start_game(gdir, "-nautsjob", str(job), *GAME_ARGS)
        sess = None
        for _ in range(100):
            try:
                sess = frida.attach(self.proc.pid); break
            except Exception:
                time.sleep(0.2)
        if sess is None:
            self.proc.kill(); raise SystemExit("frida attach failed")
        self.sc = sess.create_script((HERE / "frida" / "extract_cc.js").read_text(encoding="utf-8"))
        self.q = queue.Queue(); self.ready = threading.Event()
        def on(msg, data):
            p = msg.get("payload", msg)
            if isinstance(p, dict) and p.get("t") == "ready": self.ready.set()
            elif isinstance(p, dict) and p.get("t") == "res": self.q.put(p["res"])
            elif msg.get("type") == "error": print("script error:", msg.get("description"), flush=True)
        self.sc.on("message", on); self.sc.load()

    def parse(self, items, timeout=600):
        blob, meta = bytearray(), []
        for it in items:
            meta.append({"key": it["key"], "version": it["version"], "off": len(blob), "len": len(it["data"])})
            blob += it["data"]
        self.sc.post({"type": "op", "items": meta}, data=bytes(blob))
        return self.q.get(timeout=timeout)

    def close(self):
        try: self.sc.post({"type": "op", "done": True})
        except Exception: pass
        time.sleep(1)
        try: self.proc.kill()
        except Exception: pass


def chunks(folder: Path):
    out = []
    for f in folder.iterdir():
        m = CHUNK_RE.match(f.name)
        if m: out.append((float(m.group(2)), float(m.group(3)), f))
    return sorted(out)


def extract_replay(inst: Instance, rep) -> dict:
    items, meta = [], {}
    for t0, t1, f in chunks(rep.folder):
        items.append({"key": f.name, "version": rep.version, "data": f.read_bytes()})
        meta[f.name] = (t0, t1)
    t = time.time()
    res = inst.parse(items)
    blocks = []
    for r in res:
        t0, t1 = meta[r["key"]]
        blocks.append({"file": r["key"], "start": t0, "end": t1, "consumed": r.get("consumed"), "err": r.get("err"),
                       "recs": r.get("recs", [])})
    return {"replay": rep.name, "replay_id": rep.replay_id, "version": rep.version, "secs": round(time.time() - t, 2),
            "players": [vars(p) for p in rep.players], "blocks": blocks}


def replay_list(args) -> list[str]:
    """--replay names plus the names in --replay-file (one per line)."""
    names = list(args.replay or [])
    if getattr(args, "replay_file", None):
        names += [ln.strip() for ln in Path(args.replay_file).read_text(encoding="utf-8").splitlines() if ln.strip()]
    return names


def select(args):
    reps = []
    names = replay_list(args)
    if names:
        for name in names:
            r = read_replay(REPLAYS / name)
            if r: reps.append(r)
        return reps
    for r in iter_replays(REPLAYS, version=range(414, 424)):
        p = r.player(args.player) if args.player else r.local_player
        if p and (not args.cls or p.class_name == args.cls):
            reps.append(r)
    return reps[: args.limit] if args.limit else reps


def cmd_extract(args):
    DATA.mkdir(parents=True, exist_ok=True)
    # a small window in the screen corner, behind other windows: out of the way, and unlike a hidden or
    # off-screen window (measured: ~7x slower) the game keeps full speed
    GAME_ARGS[:] = jobs.window_args(args.window or "") + ([] if args.show else ["-nautscorner"])
    def bad(path):
        try: return any(b["err"] for b in json.loads(path.read_text(encoding="utf-8"))["blocks"])
        except Exception: return True
    todo = [r for r in select(args) if args.force or not (DATA / f"{r.name}.json").exists() or bad(DATA / f"{r.name}.json")]
    print(f"{len(todo)} replays to extract", flush=True)
    inst, n = None, 0
    t_all = time.time()
    try:
        for r in todo:
            if inst is None or n >= args.per_instance:
                if inst: inst.close()
                t = time.time(); inst = Instance(); inst.ready.wait(300); n = 0
                print(f"instance pid {inst.proc.pid} ready in {time.time()-t:.0f}s", flush=True)
            # the instance only gets to the per-frame hook once the game runs; the first parse waits for it
            d = extract_replay(inst, r); n += 1
            if any(b["err"] for b in d["blocks"]):       # parser state broken / out of memory: fresh instance, retry once
                print(f"{r.name}: errors, restarting instance", flush=True)
                inst.close(); inst = Instance(); inst.ready.wait(300); n = 0
                d = extract_replay(inst, r); n += 1
            (DATA / f"{r.name}.json").write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
            errs = sum(1 for b in d["blocks"] if b["err"])
            print(f"{r.name}: {len(d['blocks'])} blocks, {errs} errors, {d['secs']}s", flush=True)
    finally:
        if inst: inst.close()
    print(f"done in {time.time()-t_all:.0f}s", flush=True)


# ------------------------------------------------------------------ analysis (pure Python)
EV_TYPES = {0: "BeingHealed", 1: "BeingDamaged", 2: "Healing", 3: "Damaging", 4: "SolarGained", 5: "BeingDotted", 6: "Dotting"}
_names = None
def names():
    global _names
    if _names is None:
        _names = json.loads((HERE / "names_423.json").read_text())
    return _names
def anim_name(i): return names()["1c"].get(str(i), str(i))
def set_name(i): return names()["18"].get(str(i), str(i))


def step(track, t, default=None):
    """value of a (time, value) step track at time t (last key with time <= t)"""
    v = default
    for kt, kv in track:
        if kt <= t + 1e-6: v = kv
        else: break
    return v


def lives(data):
    """All record segments of every player with absolute times: list of dicts."""
    out = []
    for b in data["blocks"]:
        for r in b["recs"]:
            if "err" in r: continue
            s = b["start"]
            r = dict(r); r["abs0"] = s + r["t0"]; r["abs1"] = s + r["t1"]; r["bstart"] = s; r["bend"] = b["end"]
            out.append(r)
    return out


def analyze_replay(data, chat_kills, player="", window=5.0):
    recs = lives(data)
    me = [r for r in recs if r["name"] and same_name(r["name"], player)]
    if not me: return []
    slot = me[0]["id"][2]
    by_slot = {}
    for r in recs: by_slot.setdefault(r["id"][2], r["name"])
    # Damaging events from the player (type 3, source slot == player slot), absolute time
    hits, bolas, clouds = [], [], []
    for r in me:
        heals = {round(e[0], 3) for e in r["ev"] if e[3] == 0}
        for t, val, f1c, typ, src, tgt in r["ev"]:
            if typ == 3 and tgt[1] == 1:
                hits.append({"t": r["bstart"] + t, "val": val, "tgt": tuple(tgt), "heal": round(t, 3) in heals})
        bolas += [r["bstart"] + a[0] for a in r["anim"] if "BOLAS" in anim_name(a[1]).upper()]
        clouds += [(r["bstart"] + t, r["bstart"] + te) for t, te, i in r["fx"] if "BLOODCLOUD" in anim_name(i).upper()]
    hits.sort(key=lambda h: h["t"])
    ctx = {"hits": hits, "bolas": bolas, "clouds": clouds}
    # deaths: a player's record (life) ends inside a block while the next life of the same slot starts
    moments = []
    my_kills = [k for k in chat_kills if same_name(k.killer, player)]
    for k in my_kills:
        # the victim's life that ended closest to the chat second (chat time = floor of the death time)
        cands = [r for r in recs if r["name"] and same_name(r["name"], k.victim) and r["abs1"] < r["bend"] - 1e-3
                 and k.time - 1.5 <= r["abs1"] <= k.time + 1.5]
        if not cands: continue
        life = min(cands, key=lambda r: abs(r["abs1"] - (k.time + 0.5)))
        tdeath = life["abs1"]
        # the victim's full HP history for that life id (it can span several blocks)
        lid = life["id"]
        segs = sorted([r for r in recs if r["id"] == lid and r["name"] == life["name"]], key=lambda r: r["abs0"])
        hp = []
        for sgm in segs: hp += [(sgm["bstart"] + t, v) for t, v in sgm["hp"]]
        maxhp = [(sgm["bstart"] + t, v) for sgm in segs for t, v in sgm["maxhp"]]
        my_hits = [h for h in hits if tuple(h["tgt"]) == tuple(lid) and h["t"] <= tdeath + 0.05]
        last = my_hits[-1] if my_hits else None
        m = {"replay": data["replay"], "replay_id": data["replay_id"], "victim": k.victim, "victim_class": life["cls"],
             "chat_time": k.time, "time": round(tdeath, 3)}
        # every damage number the victim received in that life (any source): type 1 on the victim's own record
        vdmg = sorted((sg["bstart"] + e[0], e[1]) for sg in segs for e in sg["ev"] if e[3] == 1)
        if last and tdeath - last["t"] <= 0.25:
            tf = last["t"]
            m["final_hit_time"] = round(tf, 3)
            m["final_hit_damage"] = last["val"]
            same = [h["val"] for h in my_hits if abs(h["t"] - tf) < 1e-3]
            if len(same) > 1: m["final_frame_hits"] = same
            frame_total = sum(v for t, v in vdmg if abs(t - tf) < 1e-3)
            m["final_frame_damage_total"] = frame_total or sum(same)
            # HP before the final frame: last HP key before it, minus damage numbers after that key that the
            # key cannot contain yet (the HP track lags the numbers by 0-0.16 s; remote HP is floored to 10)
            keys = [(t, v) for t, v in hp if t < tf - 1e-4]
            if keys:
                tk, vk = keys[-1]
                pending = sum(v for t, v in vdmg if tk - 0.01 < t < tf - 1e-3)
                est = vk - pending
                m["victim_hp_before"] = est
                m["victim_hp_key"] = [round(tk, 3), vk]
                m["victim_maxhp"] = step(maxhp, tf)
                m["overkill"] = m["final_frame_damage_total"] - est
                m["others_in_final_frame"] = m["final_frame_damage_total"] - sum(same)
        # player's own HP at the kill
        my_hp = []; my_max = []
        for r in me:
            my_hp += [(r["bstart"] + t, v) for t, v in r["hp"]]; my_max += [(r["bstart"] + t, v) for t, v in r["maxhp"]]
        my_hp.sort(); my_max.sort()
        m["player_hp"] = step(my_hp, tdeath); m["player_maxhp"] = step(my_max, tdeath)
        # player's animation and skill buttons at the final hit (ability attribution)
        th = m.get("final_hit_time", tdeath)
        cur = next((r for r in me if r["abs0"] - 1e-3 <= th <= r["abs1"] + 1e-3), None)
        if cur:
            rel = th - cur["bstart"]
            a = step([(x[0], x[1]) for x in cur["anim"]], rel)
            m["player_anim"] = anim_name(a) if a is not None else None
            m["player_buttons"] = [set_name(step(bt, rel)) if bt else None for bt in cur["btn"]]
            # recent animations (last 1.0 s) for context
            m["player_recent_anims"] = sorted({anim_name(x[1]) for x in cur["anim"] if rel - 1.0 <= x[0] <= rel})
        # effects on the victim around the final hit
        fx = []
        for sgm in segs:
            for t, t_end, i in sgm["fx"]:
                at_ = sgm["bstart"] + t
                if th - 0.6 <= at_ <= th + 0.05: fx.append((round(at_ - th, 3), anim_name(i)))
        m["victim_effects"] = sorted(fx)
        moments.append(m)
    # kinds
    times = sorted(m["chat_time"] for m in moments)
    for m in moments:
        kinds = []
        near = [t for t in [k.time for k in my_kills] if abs(t - m["chat_time"]) <= window]
        if len(near) == 1: kinds.append("single")
        if m.get("overkill") is not None and m["final_frame_damage_total"] > 0:
            m["overkill_ratio"] = round(m["overkill"] / m["final_frame_damage_total"], 3)
            # victim had (almost) exactly the hit's damage left: overkill <= 15 % of the final frame (>= -10:
            # remote HP is floored to 10, slightly negative values are rounding/lag)
            if m["overkill"] < -10: m["hp_estimate_unreliable"] = True
            if -10 <= m["overkill"] <= max(10, 0.15 * m["final_frame_damage_total"]):
                kinds.append("just_enough")
        if m.get("player_hp") is not None and m.get("player_maxhp") and m["player_hp"] <= 0.2 * m["player_maxhp"]:
            kinds.append("low_hp_player")
        ab, why = ability_of(m, ctx)
        m["ability"] = ab; m["ability_evidence"] = why
        if ab in ("evil_eye", "rage"): kinds.append("ability_kill")
        if ab == "evil_eye": kinds.append("skillshot_kill")
        m["kinds"] = kinds
    return moments


def ability_of(m, ctx):
    """Ayla (Vampire): which ability dealt the final hit. Returns (ability, evidence).
    Found from the data (see report): Evil Eye (internal 'Bolas') = one big hit 0.1-1.0 s (mostly 0.1-0.3 s) after a
    CH_VAMPIRE002_BOLASAIM* animation; the auto attack heals Ayla (a type-0 'BeingHealed' number at the
    same instant = lifesteal); Rage (internal 'Lifesteal', the blood cloud) = non-healing ticks while a
    SFX_VAMPIRE002_BLOODCLOUD* effect is on Ayla."""
    if "final_hit_time" not in m: return None, "no final hit found"
    t, val = m["final_hit_time"], m["final_hit_damage"]
    hits = ctx["hits"]
    near = [h for h in hits if abs(h["t"] - t) <= 20]
    vals = sorted(h["val"] for h in near) or [val]
    med = max(1, vals[len(vals) // 2])
    if any(0 <= t - b <= 1.0 for b in ctx["bolas"]) and val >= 2.2 * med:
        return "evil_eye", f"BOLASAIM anim {min(t - b for b in ctx['bolas'] if 0 <= t - b <= 1.0):.2f}s before, damage {val} vs median {med}"
    me_now = [h for h in hits if abs(h["t"] - t) < 1e-3 and h["heal"]]
    if me_now:
        return "attack", "lifesteal heal at the same instant"
    same = [h for h in near if h["val"] == val and abs(h["t"] - t) > 1e-3]
    if len(same) >= 2:
        frac = sum(h["heal"] for h in same) / len(same)
        if frac >= 0.6: return "attack", f"{len(same)} other {val}-hits within 20 s, {frac:.0%} with lifesteal"
        in_cloud = any(a - 0.05 <= t <= b + 0.05 for a, b in ctx["clouds"])
        if frac <= 0.25 and in_cloud: return "rage", f"blood cloud active; {len(same)} other {val}-hits within 20 s, {frac:.0%} with lifesteal"
    in_cloud = any(a - 0.05 <= t <= b + 0.05 for a, b in ctx["clouds"])
    return None, f"unclear (blood cloud {'on' if in_cloud else 'off'}, {len(same)} same-value hits)"


def cmd_analyze(args):
    out = []
    only = set(replay_list(args))
    for f in sorted(DATA.glob("Replay_*.json")):
        if only and f.stem not in only:
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "replay" not in data:
                raise ValueError("not a replay record")
        except (OSError, ValueError) as e:
            print(f"{f.name}: skipped ({e}) - extract it again", flush=True)
            continue
        rep = read_replay(REPLAYS / data["replay"])
        if rep is None:
            continue
        player = args.player or (rep.local_player.name if rep.local_player else "")
        out += analyze_replay(data, kills(rep), player)
    Path(args.o).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{len(out)} kills -> {args.o}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract"); e.add_argument("--player", default=""); e.add_argument("--class", dest="cls", default="Vampire")
    e.add_argument("--limit", type=int); e.add_argument("--replay", nargs="*"); e.add_argument("--force", action="store_true")
    e.add_argument("--replay-file", help="text file with one replay folder name per line")
    e.add_argument("--window", default="480x270", help="game window size while reading (default 480x270; "
                   "empty = the game's own full-screen setting)")
    e.add_argument("--show", action="store_true", help="normal game window (default: small, in the screen corner, behind other windows)")
    e.add_argument("--per-instance", type=int, default=12)
    a = sub.add_parser("analyze"); a.add_argument("--player", default=""); a.add_argument("-o", default="moments.json")
    a.add_argument("--replay", nargs="*"); a.add_argument("--replay-file", help="only these replays (one name per line)")
    args = ap.parse_args(argv)
    {"extract": cmd_extract, "analyze": cmd_analyze}[args.cmd](args)


if __name__ == "__main__":
    main()
