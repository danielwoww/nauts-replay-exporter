"""A grab bag of other things the library can do. Run one with:

    python examples/more_examples.py deaths --player YourName
    python examples/more_examples.py first-bloods
    python examples/more_examples.py full-match --replay Replay_2026_04_30_19_17_11 --camera auto
    python examples/more_examples.py vs --player YourName --victim SomeRival
    python examples/more_examples.py stats --player YourName
"""
import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import nautsexport as nx

ap = argparse.ArgumentParser()
ap.add_argument("what", choices=["deaths", "first-bloods", "full-match", "vs", "stats"])
ap.add_argument("--player"); ap.add_argument("--character"); ap.add_argument("--victim")
ap.add_argument("--replay", help="replay folder name for full-match")
ap.add_argument("--camera", default="follow")
ap.add_argument("--limit", type=int, default=20)
ap.add_argument("--output", default="clips/examples")
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()

game = nx.game.game_dir()
replays = list(nx.iter_replays(nx.game.replays_dir(game), version=nx.game.PLAYABLE_VERSIONS))
clips: list[nx.Clip] = []

if a.what == "deaths":
    # every death of the player, 8 s before to 2 s after - useful to review mistakes
    clips = nx.finders.kill_clips(replays, a.player, a.character, pre=8, post=2, deaths=True)

elif a.what == "first-bloods":
    # the first kill of every match, whoever made it, with the automatic camera
    for r in replays:
        fb = nx.first_blood(r)
        if fb:
            t, who = fb
            clips.append(nx.Clip(id=f"{len(clips) + 1:04d}", replay=r.name, replay_id=r.replay_id,
                                 start=max(0, t - 6), duration=9, camera="auto",
                                 name=f"{r.name}_firstblood_{who}"[:80]))

elif a.what == "full-match":
    r = nx.read_replay(nx.game.replays_dir(game) / a.replay)
    clips = [nx.finders.match_clip(r, a.player or (r.local_player.name if r.local_player else ""), a.camera)]

elif a.what == "vs":
    # every time the player killed one specific opponent
    for c in nx.finders.kill_clips(replays, a.player, a.character):
        if nx.events.same_name(c.meta["victim"], a.victim or ""):
            clips.append(c)

elif a.what == "stats":
    # no export: kill / death / multikill statistics per character
    stats = collections.defaultdict(lambda: collections.Counter())
    for r in replays:
        name = nx.finders.resolve_player(r, a.player)
        p = name and r.player(name)
        if not p:
            continue
        s = stats[p.class_name]
        s["games"] += 1
        s["kills"] += len(nx.kills_by(r, name))
        s["deaths"] += len(nx.deaths_of(r, name))
        for mk in nx.multikills(r, name):
            s[mk.label.lower()] += 1
    for cls, s in sorted(stats.items(), key=lambda kv: -kv[1]["games"]):
        kd = s["kills"] / max(1, s["deaths"])
        print(f"{cls:12} games {s['games']:4}  K {s['kills']:5}  D {s['deaths']:5}  K/D {kd:4.2f}  "
              f"double {s['double']:3}  triple {s['triple']:3}")
    sys.exit()

clips = clips[:a.limit]
print(f"{len(clips)} clips")
for c in clips:
    print("  ", c.name or c.id)
if clips and not a.dry_run:
    nx.export(clips, nx.Settings(output=Path(a.output), camera=a.camera))
