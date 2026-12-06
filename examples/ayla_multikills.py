"""Export every double/triple kill a player made as a given character.

    python examples/ayla_multikills.py --player YourName --character ayla --workers 2

This is the original use case of the project: one clip per multikill, camera following the player,
8 s before the first kill to 4 s after the last, top bar / bought items / music hidden.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import nautsexport as nx

ap = argparse.ArgumentParser()
ap.add_argument("--player", help="player name (default: whoever recorded each replay)")
ap.add_argument("--character", default="ayla")
ap.add_argument("--min-kills", type=int, default=2, help="2 = doubles and up, 3 = triples and up")
ap.add_argument("--workers", type=int, default=1)
ap.add_argument("--output", default="clips/multikills")
ap.add_argument("--dry-run", action="store_true", help="only list what would be exported")
a = ap.parse_args()

game = nx.game.game_dir()
replays = list(nx.iter_replays(nx.game.replays_dir(game), version=nx.game.PLAYABLE_VERSIONS))
clips = nx.finders.multikill_clips(replays, player=a.player, character=a.character, min_kills=a.min_kills)
print(f"{len(clips)} multikills in {len({c.replay for c in clips})} replays")
for c in clips:
    print(f"  {c.name}  victims: {', '.join(c.meta['victims'])}")
if not a.dry_run:
    nx.export(clips, nx.Settings(workers=a.workers, output=Path(a.output)))
