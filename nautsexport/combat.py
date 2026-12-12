"""Join the recorded kill feed to character lives, damage numbers and HP samples."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from functools import lru_cache

from .blocks import BlockError, chunks, parse_block, parse_continuous
from .events import same_name
from .game import BUNDLE

# This category is a filter policy, not a flag stored by the game. Use class-qualified
# names: Hyper's Bolas is a different skill from Vampire's. Keep the original icon too.
SKILLSHOTS = {
    "vampire_bolas": "evil_eye", "blazer_detonator": "ball_lightning",
    "hunter_snipe": "snipe", "chameleon_tongue": "tongue",
    "captain_anchorhook": "anchor_hook", "poacher_chain": "chain",
    "cowboy_grenade": "dynamite", "cowboy_bull": "bull",
    "paladin_hammer": "hammer", "butterfly_cocoon": "cocoon",
    "maw_spit": "spit", "hyper_bolas": "sticky_bomb",
    "wakuwaku_rocket": "rocket", "turretguy_turretrocket": "turret_rocket",
    "shaman_spirit": "spirit", "shifter_bond": "bond",
    "spy_blackhole": "black_hole", "boizor_slowmoshot": "slowmo_shot",
    "gladiator_hook": "hook", "wozzle_firebomb0": "fire_bomb",
    "wozzle_firebomb1": "fire_bomb", "wozzle_frostbomb": "frost_bomb",
}
_BASIC = {"captain_shoot", "captain_melee", "butterfly_shoot", "turretguy_turretattack",
          "wozzle_firearrow0", "wozzle_firearrow1", "wozzle_frostarrow0", "wozzle_frostarrow1"}

# Inferred from corresponding button slots and contiguous icon sequences in 317.
# Only translate observed class-specific IDs. Never apply a global offset.
_LEGACY_ICONS = {
    "Vampire": {4866: 5769, 4868: 5771, 4880: 5783},
    "Hunter": {4756: 5645, 4759: 5648, 4761: 5650},
    "Blazer": {4667: 5526, 4668: 5527, 4669: 5528},
    "Cowboy": {4723: 5591, 4724: 5593, 4725: 5595},
    "Paladin": {4796: 5686, 4797: 5687, 4798: 5688},
    "Captain": {4687: 5555, 4689: 5557, 4699: 5567},
    "Chameleon": {4701: 5569, 4704: 5572},
    "Maw": {4776: 5666, 4778: 5668},
    "Dasher": {4733: 5612, 4735: 5614, 4737: 5616},
}


@lru_cache(maxsize=1)
def _names():
    path = BUNDLE / "analysis" / "closecall" / "names_423.json"
    return json.loads(path.read_text(encoding="utf-8"))


def resource_name(key, version, table="18"):
    """Build 317 has a different resource order. Keep its IDs numeric."""
    if not key or not (version == 412 or 414 <= version <= 423):
        return None
    name = _names()[table].get(str(key))
    return name if name and not name.startswith("@") else None


def ability(icon, cls):
    """Return a short skill name and category, only for a matching character icon."""
    if not icon:
        return None, None
    raw = icon.lower()
    prefix = next((p for p in ("ui_skillbutton_", "ui_gmtbutton_") if raw.startswith(p)), None)
    if not prefix:
        return None, None
    key = raw[len(prefix):]
    owner, _, skill = key.partition("_")
    if not skill or not (owner == cls.lower() or (cls == "Heavy" and owner == "turretguy")):
        return None, None
    if key in SKILLSHOTS:
        return SKILLSHOTS[key], "skillshot"
    if skill.startswith("attack") or key in _BASIC:
        return "attack", "attack"
    if key.startswith("vampire_lifesteal"):
        return "rage", "ability"
    return skill, "ability"


def companion_path(path):
    if path.suffix == ".b":
        return path.with_suffix(".c")
    return path.with_name(path.name.replace("Replay_", "Replay_Continuous_", 1)).with_suffix(".continuousData")


def read_block(path, version, full=False):
    """Keep combat and economy tracks by default. Full mode includes world and NPC data."""
    block = parse_block(path.read_bytes(), version)
    companion = companion_path(path)
    if companion.exists():
        try:
            block["continuous"] = parse_continuous(companion.read_bytes())
        except (OSError, BlockError) as exc:
            if full:
                raise BlockError(f"{companion.name}: {exc}") from exc
            block["continuous_error"] = str(exc)
    for r in block["recs"]:
        r["entry_id"] = block["entries"][r["entry"]]["id"]
    if full:
        return block
    keep = ("name", "cls", "team", "id", "entry_id", "t0", "t1", "hp", "maxhp", "btn", "anim", "ev", "fx", "position")
    recs = [{k: r[k] for k in keep} for r in block["recs"] if r["name"] and r["id"][1]]
    return {k: block[k] for k in ("events", "consumed", "format", "continuous", "continuous_error")
            if k in block} | {"recs": recs}


def extract_replay(rep, full=False):
    """Read an entire replay without the game, any cache, or Chatlog.info."""
    blocks = []
    for start, end, path in chunks(rep.folder):
        try:
            block = read_block(path, rep.version, full)
        except (OSError, BlockError) as exc:
            raise BlockError(f"{path.name}: {exc}") from exc
        block.update(file=path.name, start=start, end=end, err=None)
        blocks.append(block)
    if not blocks:
        raise BlockError(f"no replay blocks in {rep.folder}")
    return dict(replay=rep.name, replay_id=rep.replay_id, version=rep.version, full=full,
                players=[vars(p) for p in rep.players], blocks=blocks)


def _track(segments, key, start=-math.inf, end=math.inf):
    for base, rec in segments:
        if base > end or base + rec["t1"] < start:
            continue
        for t, *values in rec[key]:
            if start <= base + t <= end:
                yield base + t, *values


def _last(segments, key, t):
    for base, rec in reversed(segments):
        if base <= t:
            for at, *values in reversed(rec[key]):
                if at + base <= t + 1e-6:
                    return values[0] if len(values) == 1 else values


def _damage(m, source, target, t):
    # The kill icon is authoritative. Damage and remaining HP are estimates from
    # separate tracks, which can arrive slightly earlier/later than the announcement.
    hits = [(at, val, extra, kind) for at, val, extra, kind, src, dst in _track(source, "ev", t-.35, t+1)
            if kind in (3, 6) and src == m["source_id"] and dst == m["target_id"]]
    frame = [v for at, v, _, typ, _, _ in _track(target, "ev", t-.001, t+.001)
             if typ in (1, 5) and abs(at-t) < .001]
    # Remote players can get their outgoing number several ticks after the victim
    # dies. Require a matching received value for those delayed numbers.
    matched = [h for h in hits if h[1] in frame]
    candidates = matched or [h for h in hits if abs(h[0]-t) <= .05]
    if not candidates:
        if frame:
            m["final_frame_damage_total"] = sum(frame)
        return t
    # Prefer the last value on the victim's frame, then the closest source timestamp.
    at, val, extra, kind = min(reversed(candidates),
                               key=lambda h: (bool(frame) and h[1] != frame[-1], abs(h[0]-t)))
    tf = t if matched else at
    same = [v for time, v, _, _ in candidates if abs(time-at) < .001]
    total = sum(frame) or sum(same)
    m.update(final_hit_time=round(tf, 4), damage_number_time=round(at, 4),
             damage_evidence="both_tracks" if matched else "source_only",
             final_hit_damage=val, final_hit_extra=extra,
             final_hit_type=kind, final_frame_hits=same, final_frame_damage_total=total)
    # Only damage since the last HP key can affect this estimate. A life can
    # span dozens of chunks, each with a separate variable-length damage track.
    key = next(((base + at, hp) for base, rec in reversed(target) if base <= tf-.0001
                for at, hp in reversed(rec["hp"]) if base + at <= tf-.0001), None)
    if key:
        tk, vk = key
        received = _track(target, "ev", tk-.01, min(tf, t+.001))
        est = vk - sum(v for at, v, _, typ, _, _ in received if typ in (1, 5) and tk-.01 < at < tf-.001)
        over = total - est
        m.update(victim_hp_before=est, victim_hp_key=[round(tk, 4), vk],
                 victim_maxhp=_last(target, "maxhp", tf), overkill=over,
                 others_in_final_frame=max(0, total-sum(same)))
        if total > 0:
            m["overkill_ratio"] = round(over / total, 3)
            if over < -10:
                m["hp_estimate_unreliable"] = True
            if -10 <= over <= max(10, .15 * total):
                m["kinds"].append("just_enough")
    return tf


def _economy(entries, t, version):
    """Join via the persistent entry ID, not the life ID which changes on respawn."""
    state = {}
    upgrades = []
    for base, entry in entries:
        if base > t:
            break
        tracks = entry["tracks"]
        for field, track in zip(("solar", "solar_total", "solar_spent", "kills", "deaths"), tracks):
            for at, value in track:
                if base + at <= t:
                    state[field] = value
        for at, key in tracks[7]:
            if base + at <= t:
                upgrades.append([round(base + at, 4), key, resource_name(key, version, "20")])
    return {**state, "upgrades": upgrades}


def analyze_replay(data, player=None, window=5.0):
    """All type-11 player kills, optionally restricted to one killer. No English text required."""
    version = data["version"]
    lives = defaultdict(list)
    entries = defaultdict(list)
    events = []
    for b in data["blocks"]:
        for entry in b.get("continuous", {}).get("entries", []):
            entries[tuple(entry["id"])].append((b["start"], entry))
        for r in b["recs"]:
            if r["name"] and r["id"][1]:
                lives[tuple(r["id"])].append((b["start"], r))
        for e in b["events"]:
            if e["type"] == 11:
                events.append((b["start"] + e["time"], e, b["file"]))
    moments = []
    by_player = defaultdict(list)
    for t, e, filename in sorted(events, key=lambda x: x[0]):
        source = lives.get(tuple(e["source"]))
        target = lives.get(tuple(e["target"]))
        if not source or not target:  # environmental or creep kills remain in the raw event list
            continue
        killer = source[0][1]
        victim = target[0][1]
        if player and not same_name(killer["name"], player):
            continue
        inferred = _LEGACY_ICONS.get(killer["cls"], {}).get(e["key"]) if version == 317 else None
        icon = resource_name(inferred, 423) if inferred else resource_name(e["key"], version)
        ab, category = ability(icon, killer["cls"])
        kinds = ["kill"]
        if category in ("ability", "skillshot"):
            kinds.append("ability_kill")
        if category == "skillshot":
            kinds.append("skillshot_kill")
        m = dict(replay=data["replay"], replay_id=data["replay_id"], version=version, block=filename,
                 killer=killer["name"], killer_class=killer["cls"], killer_team=killer["team"],
                 victim=victim["name"], victim_class=victim["cls"], victim_team=victim["team"],
                 time=round(t, 4), source_id=e["source"], target_id=e["target"],
                 ability=ab, ability_id=e["key"], ability_icon=icon, ability_category=category,
                 ability_mapping="inferred_317" if inferred else ("table_423" if ab else "unknown"),
                 ability_evidence=f"recorded kill event 11, icon {e['key']}", kinds=kinds)
        th = _damage(m, source, target, t)
        for role, rec in (("player", killer), ("victim", victim)):
            history = entries.get(tuple(rec.get("entry_id", ())))
            if history:
                m[role + "_stats"] = _economy(history, t, version)
        m["player_hp"] = _last(source, "hp", t)
        m["player_maxhp"] = _last(source, "maxhp", t)
        if m["player_hp"] is not None and m["player_maxhp"] and m["player_hp"] <= .2 * m["player_maxhp"]:
            kinds.append("low_hp_player")
        m["player_position"] = _last(source, "position", th)
        m["victim_position"] = _last(target, "position", th)
        if m["player_position"] and m["victim_position"]:
            m["distance"] = round(math.dist(m["player_position"], m["victim_position"]), 4)
        def animation(key):
            return resource_name(key, version, "1c") or str(key)
        current = _last(source, "anim", th)
        m["player_anim"] = animation(current[0]) if current else None
        m["player_recent_anims"] = [animation(key) for _, key, _ in _track(source, "anim", th-1, th)]
        m["victim_effects"] = [[round(at-th, 4), animation(key)]
                               for at, _, key in _track(target, "fx", th-.6, th+.05)]
        m["player_buttons"] = []
        for i in range(4):
            key = next((key for base, rec in reversed(source) if base <= th + 1e-6
                        for at, key in reversed(rec["btn"][i])
                        if base + at <= th + 1e-6), None)
            m["player_buttons"].append(resource_name(key, version) or key)
        moments.append(m)
        by_player[killer["name"]].append(m)
    for group in by_player.values():
        for m in group:
            if sum(abs(math.floor(x["time"]) - math.floor(m["time"])) <= window for x in group) == 1:
                m["kinds"].append("single")
    return moments
