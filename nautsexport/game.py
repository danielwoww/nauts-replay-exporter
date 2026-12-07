"""Game install helpers: paths, installing the exporter DLL, and the ffmpeg the game's encoder uses."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

DEFAULT_GAME_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Awesomenauts")
SUPPORTED_BUILD = 423                     # "Version 5.0.1a": the build the exporter DLL patches
# replay versions build 423 can play with the exporter: 4.7.2 (412, with the 30-bit player-id switch) and
# the 5.0 betas .. 5.0.1a (414-423). Older replays (e.g. 317) are not supported.
PLAYABLE_VERSIONS = frozenset({412, *range(414, 424)})
REPO = Path(__file__).resolve().parent.parent
DLL_SOURCE = REPO / "exporter" / "xinput1_3.dll"


def game_dir(path: str | os.PathLike | None = None) -> Path:
    p = Path(path or os.environ.get("NAUTS_GAME_DIR") or DEFAULT_GAME_DIR)
    if not (p / "Awesomenauts.exe").exists():
        raise SystemExit(f"Awesomenauts.exe not found in {p} - pass --game-dir or set NAUTS_GAME_DIR")
    return p


def replays_dir(game: Path) -> Path:
    return game / "Data" / "Replays"


def encoder_dir(game: Path) -> Path:
    return game / "Data" / "ReplayEncoder"


def steam_running() -> bool:
    out = subprocess.run(["tasklist", "/fi", "imagename eq steam.exe", "/nh"], capture_output=True, text=True).stdout
    return "steam.exe" in out.lower()


def require_steam(log=print) -> None:
    """Without a Steam login the game shows an "Establishing connection... Connecting to Steam" popup. The
    exporter DLL closes it the way the game's own "Play offline" button does (offline mode), so Steam is not
    needed; set NAUTS_REQUIRE_STEAM=1 to refuse to export without it (the old behaviour)."""
    if steam_running():
        return
    if os.environ.get("NAUTS_REQUIRE_STEAM"):
        raise SystemExit("Steam is not running - start Steam first (NAUTS_REQUIRE_STEAM is set)")
    log("Steam is not running - exporting in offline mode (the DLL closes the 'Connecting to Steam' popup)")


def is_running() -> bool:
    out = subprocess.run(["tasklist", "/fi", "imagename eq Awesomenauts.exe", "/nh"],
                         capture_output=True, text=True).stdout
    return "Awesomenauts.exe" in out


# ---------------------------------------------------------------- exporter DLL
def install_exporter(game: Path, dll: Path = DLL_SOURCE) -> None:
    """Put the proxy xinput1_3.dll in the game folder; the game's own copy becomes xinput1_3_orig.dll.
    The proxy is inert unless the game is started with -nautsjob."""
    if not dll.exists():
        raise SystemExit(f"{dll} not found - build it with exporter\\build.bat (see docs/INSTALL.md)")
    real, orig = game / "xinput1_3.dll", game / "xinput1_3_orig.dll"
    if not orig.exists():
        if not real.exists():
            raise SystemExit(f"{real} is missing - verify the game files in Steam first")
        real.rename(orig)
    for old in game.glob("xinput1_3.dll.old*"):             # copies moved aside while a game had them loaded
        try:
            old.unlink()
        except OSError:
            pass
    if not real.exists() or real.read_bytes() != dll.read_bytes():
        try:
            shutil.copyfile(dll, real)
        except PermissionError:                              # a running game instance has it loaded:
            real.replace(game / f"xinput1_3.dll.old{os.getpid()}")   # loaded DLLs can be renamed, not overwritten
            shutil.copyfile(dll, real)


def uninstall_exporter(game: Path) -> bool:
    real, orig = game / "xinput1_3.dll", game / "xinput1_3_orig.dll"
    if not orig.exists():
        return False
    real.unlink(missing_ok=True)
    orig.rename(real)
    return True


def exporter_installed(game: Path) -> bool:
    return (game / "xinput1_3_orig.dll").exists()


# ---------------------------------------------------------------- ffmpeg used by the in-game encoder
# The game runs <game>\Data\ReplayEncoder\ffmpeg-gpl\ffmpeg_windows.exe if it exists, else ffmpeg-lgpl\.
# x264 (and the "custom" codec) are offered only if `ffmpeg-gpl\ffmpeg -version` mentions --enable-libx264,
# so the exe must exist under both names. customCommand.txt replaces the "-vcodec ..." flags for codec 6.
def ffmpeg_status(game: Path) -> dict:
    enc = encoder_dir(game)
    gpl = enc / "ffmpeg-gpl" / "ffmpeg_windows.exe"
    out = {"gpl_ffmpeg": gpl.exists(), "x264_check_exe": (enc / "ffmpeg-gpl" / "ffmpeg.exe").exists(),
           "custom_command": (enc / "customCommand.txt").read_text().strip()
           if (enc / "customCommand.txt").exists() else None}
    if gpl.exists():
        v = subprocess.run([str(gpl), "-hide_banner", "-version"], capture_output=True, text=True).stdout
        out["version"] = v.splitlines()[0] if v else "?"
        out["libx264"] = "--enable-libx264" in v
        out["nvenc"] = "--enable-nvenc" in v
    return out


def install_ffmpeg(game: Path, ffmpeg_exe: Path | None = None) -> Path:
    """Copy a full ffmpeg build into the game's ffmpeg-gpl folder (as ffmpeg_windows.exe plus an
    ffmpeg.exe hard link, which the game's x264 availability check runs)."""
    src = Path(ffmpeg_exe) if ffmpeg_exe else Path(shutil.which("ffmpeg") or "")
    if not src.is_file():
        raise SystemExit("no ffmpeg found - pass --ffmpeg PATH (a static 'full' build, e.g. gyan.dev)")
    src = src.resolve()
    dst_dir = encoder_dir(game) / "ffmpeg-gpl"
    dst_dir.mkdir(exist_ok=True)
    dst = dst_dir / "ffmpeg_windows.exe"
    shutil.copyfile(src, dst)
    link = dst_dir / "ffmpeg.exe"
    link.unlink(missing_ok=True)
    try:
        os.link(dst, link)
    except OSError:
        shutil.copyfile(dst, link)
    return dst


def remove_ffmpeg(game: Path) -> None:
    d = encoder_dir(game) / "ffmpeg-gpl"
    for n in ("ffmpeg_windows.exe", "ffmpeg.exe"):
        (d / n).unlink(missing_ok=True)


def set_custom_command(game: Path, flags: str | None) -> None:
    """Flags used by codec 6 ("custom") instead of '-vcodec ...', e.g. '-vcodec h264_nvenc -cq 19'."""
    p = encoder_dir(game) / "customCommand.txt"
    if flags:
        p.write_text(flags.strip() + "\n", encoding="ascii")
    else:
        p.unlink(missing_ok=True)
