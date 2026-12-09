"""nautsexport - export clips from Awesomenauts replays from the command line, using the game's own encoder."""
from .replays import Replay, Player, iter_replays, read_replay, class_name
from .events import kills, kills_by, deaths_of, multikills, first_blood, killing_sprees
from .jobs import Clip, Settings, export, load_clips, save_clips
from . import finders, game

__version__ = "0.5.2"

import sys as _sys
for _stream in (_sys.stdout, _sys.stderr):      # player names can contain any Unicode character
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass
