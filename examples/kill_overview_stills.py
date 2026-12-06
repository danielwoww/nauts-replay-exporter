"""Whole-map "still" shots of kill moments: the camera is fixed so the entire map is visible
(camera=overview), and a PNG is saved at the moment of the first kill.

    python examples/kill_overview_stills.py --character ayla --limit 10

Use camera="position" with x/y/zoom instead to frame a specific part of the map; the result file
(clips/stills/results_*.json) lists every map's camera boundaries (left, right, top, bottom) so you
know which coordinates exist.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import nautsexport as nx

ap = argparse.ArgumentParser()
ap.add_argument("--player")
ap.add_argument("--character", default="ayla")
ap.add_argument("--limit", type=int, default=10)
ap.add_argument("--output", default="clips/stills")
a = ap.parse_args()

game = nx.game.game_dir()
replays = nx.iter_replays(nx.game.replays_dir(game), version=nx.game.PLAYABLE_VERSIONS)
moments = nx.finders.multikill_clips(replays, player=a.player, character=a.character)[:a.limit]
stills = nx.finders.overview_stills(moments, length=2)
s = nx.Settings(output=Path(a.output))
s.flags.update(chat=False, minimap=False, gameplay_messages=True, skill_dock=False, sound=False)
nx.export(stills, s)
