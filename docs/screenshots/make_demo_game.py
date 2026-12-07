"""Make an anonymized demo "game folder" for the guide's screenshots: Replays.info / Chatlog.info of some
real replays with every player name replaced by a made-up one, player chat removed, Steam ids zeroed.
(No replay chunks: the GUI lists and searches replays from these two files; exporting needs the real game.)

    python docs\\screenshots\\make_demo_game.py <real game folder> <demo folder> [count]
"""
import random
import re
import sys
from pathlib import Path

NAMES = ["Nova", "Pixelpunk", "Blue Fox", "Kettle", "Orbit", "Mango", "Zap", "Quill", "Rook", "Tumble", "Sprocket",
         "Juniper", "Flux", "Comet", "Biscuit", "Echo", "Marble", "Nimbus", "Rocket Llama", "Static", "Wisp",
         "Pebble", "Gizmo", "Hex", "Lumen", "Moss", "Pico", "Ripple", "Sable", "Tango"]

# kill-feed / announcement lines and where the player names are in them (groups a, b)
TEMPLATES = [re.compile(t) for t in (
    r"^(?P<a>.+?) has killed (?P<b>.+)!$",
    r"^You killed (?P<a>.+)!$",
    r"^(?P<a>.+?) killed you!$",
    r"^The Killing Spree of (?P<a>.+) has ended!$",
    r"^(?P<a>.+?) (?:is on a .+|is a .+|took the lead.*|got First Blood|has made a .+|has disconnected\.|"
    r"was killed!|was Humiliated|is .+!|has connected\.|has replaced a bot\.)$",
)]
STEAM_ID = re.compile(r'(steamId|sponsorSteamId)="[^"]*"')
NAME_ATTR = re.compile(r'(?<![A-Za-z])name="([^"]*)"')


def anonymize(info: str, chat: str, rng: random.Random) -> tuple[str, str]:
    pool = NAMES[:]
    rng.shuffle(pool)
    mapping: dict[str, str] = {}

    def fake(real: str, local: bool = False) -> str:
        key = real.strip()
        if key not in mapping:
            mapping[key] = "YourName" if local else (pool.pop() if pool else f"Player{len(mapping)}")
        return mapping[key]

    def character(m: re.Match) -> str:
        attrs = m.group(0)
        name = NAME_ATTR.search(attrs).group(1)
        new = fake(name, 'local="1"' in attrs)
        attrs = NAME_ATTR.sub(lambda _: f'name="{new}"', attrs, count=1)
        return STEAM_ID.sub(lambda s: f'{s.group(1)}="#0"', attrs)

    def message(m: re.Match) -> str:
        text = m.group(1)
        for t in TEMPLATES:
            mm = t.match(text)
            if not mm:
                continue
            groups = [g for g in ("a", "b") if g in mm.groupdict() and mm.group(g)]
            for g in sorted(groups, key=mm.start, reverse=True):
                text = text[:mm.start(g)] + fake(mm.group(g)) + text[mm.end(g):]
            break
        return f'message="{text}"'

    info = re.sub(r"<Character [^>]*/>", character, info)
    lines = [ln for ln in chat.splitlines() if "<Entry" not in ln or 'chatTarget="Game"' in ln]   # no player chat
    chat = re.sub(r'message="([^"]*)"', message, "\n".join(lines))
    chat = NAME_ATTR.sub('name=""', chat)
    return info, chat


def main(src_game, dst_game, count=40):
    src = Path(src_game) / "Data" / "Replays"
    dst = Path(dst_game)
    (dst / "Data" / "Replays").mkdir(parents=True, exist_ok=True)
    (dst / "Awesomenauts.exe").write_bytes(b"")           # the GUI only checks that it exists
    folders = sorted(d for d in src.glob("Replay_*") if (d / "Replays.info").exists())
    pick = folders[-(count // 2):] + random.Random(1).sample(folders[:-(count // 2)], count - count // 2)
    rng = random.Random(7)
    for d in pick:
        info = (d / "Replays.info").read_text("utf-8", "replace")
        chat = (d / "Chatlog.info").read_text("utf-8", "replace") if (d / "Chatlog.info").exists() else ""
        info, chat = anonymize(info, chat, rng)
        out = dst / "Data" / "Replays" / d.name
        out.mkdir(exist_ok=True)
        (out / "Replays.info").write_text(info, "utf-8")
        (out / "Chatlog.info").write_text(chat, "utf-8")
    print(f"{len(pick)} anonymized replays in {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 40)
