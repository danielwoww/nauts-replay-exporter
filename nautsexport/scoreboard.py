"""One replay's roster, last recorded counters, base health and exact kill feed."""
from __future__ import annotations

from collections import defaultdict
from .blocks import chunks, parse_block
from .combat import analyze_replay
from .highlights import combat_data


def base_result(bases):
    """Health is quantized. Never decide by kills, chat language or attack direction."""
    hp = {b["team"]: b["values"][-1][1] for b in bases if b["values"] and b["team"] in (0, 1)}
    for side in (0, 1):
        if hp.get(side, 0) > 0 and hp.get(1-side) == 0:
            return side, hp
    return None, hp


def _identity(name, cls, team):
    # Some recordings replace spaces or characters outside the code page with '?'.
    return (name.strip().casefold(), cls, team)


def scoreboard(rep, data, moments):
    """Keep leavers and bots. Map persistent entries to named lives before aggregating."""
    identities = defaultdict(set)
    totals = defaultdict(dict)
    complete = True
    for block in data["blocks"]:
        for life in block["recs"]:
            if life["name"] and life["id"][1]:
                identities[tuple(life["entry_id"])].add(_identity(life["name"], life["cls"], life["team"]))
        if "continuous" not in block:
            complete = False
        for e in block.get("continuous", {}).get("entries", []):
            result = totals[tuple(e["id"])]
            for name, tr in zip(("solar", "earned", "spent", "kills", "deaths"), e["tracks"]):
                if tr:
                    result[name] = tr[-1][1]
            for name, tr in zip(("damage", "taken", "healing", "healed"), e["fields"]):
                if tr:
                    result[name] = tr[-1][1]

    # Never assign a shared entry's cumulative stats to both a leaver and a replacement.
    by_player = defaultdict(list)
    for entry, keys in identities.items():
        if len(keys) == 1 and entry in totals:
            by_player[next(iter(keys))].append(totals[entry])
    kills = defaultdict(list)
    deaths = defaultdict(int)
    for m in moments:
        kills[_identity(m["killer"], m["killer_class"], m["killer_team"])].append(m)
        deaths[_identity(m["victim"], m["victim_class"], m["victim_team"])] += 1

    rows = []
    # Reconnects can repeat the same roster row several times.
    roster = {}
    for p in rep.players:
        identity = _identity(p.name, p.class_name, p.team)
        if p.local or identity not in roster:
            roster[identity] = p
    seen = {key for keys in identities.values() for key in keys}
    for key, player in roster.items():
        if key not in seen:
            candidates = [s for s in seen if s[1:] == key[1:] and s not in roster
                          and (s[0].startswith(key[0]) or " " in key[0] or not s[0].isascii() or "?" in s[0])]
            unmatched = [s for s in roster if s[1:] == key[1:] and s not in seen]
            if len(candidates) == 1 and len(unmatched) == 1:
                key = candidates[0]
        results = by_player.get(key, [])
        unique = len(results) == 1
        stats = dict(results[0]) if unique else {}
        feed = kills.get(key, [])
        if unique and complete:
            # Absent kill/death tracks mean the counter never increased.
            stats.setdefault("kills", 0)
            stats.setdefault("deaths", 0)
        elif key in seen:
            stats.update(kills=len(feed), deaths=deaths[key], feed_only=True)
        k, d = stats.get("kills"), stats.get("deaths")
        rows.append(dict(name=player.name, character=player.class_name, team=player.team,
                         local=player.local, bot=player.bot, recorded_name=key[0],
                         kd=round(k / d, 2) if k is not None and d else None,
                         skillshots=sum("skillshot_kill" in m["kinds"] for m in feed), **stats))
    return rows, complete


def match_report(rep):
    """Return JSON-compatible match data. Only the final main block needs world decoding."""
    parts = chunks(rep.folder)
    data = combat_data(rep, parts)
    moments = analyze_replay(data)
    players, complete = scoreboard(rep, data, moments)
    final = parse_block(parts[-1][2].read_bytes(), rep.version)
    winner, hp = base_result(final["bases"])
    return dict(replay=rep.name, version=rep.version, winner=winner, base_hp=hp,
                complete_counters=complete, players=players, moments=moments)
