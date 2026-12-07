"""Drive the GUI on the anonymized demo game folder and save the screenshots used in docs/GUIDE.md.

    python docs\\screenshots\\make_demo_game.py "<real game folder>" C:\\Games\\Awesomenauts
    python docs\\screenshots\\make_screenshots.py C:\\Games\\Awesomenauts <ffmpeg.exe>

The demo folder's path is visible in the screenshots, so pick a neutral one.

Needs Pillow (pip install pillow) for saving the images; Windows only (PrintWindow).
"""
from __future__ import annotations

import ctypes
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(REPO), str(REPO / "gui")]

from PIL import Image                                       # noqa: E402

import nauts_gui as NG                                      # noqa: E402
import setup_app as SA                                      # noqa: E402

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
ctypes.windll.shcore.SetProcessDpiAwareness(2)


def grab(hwnd: int, out: Path) -> None:
    """Window contents (also when covered) via PrintWindow."""
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bih = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bih), 0)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(out, optimize=True)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(mdc); user32.ReleaseDC(hwnd, hdc)
    print("saved", out)


def toplevel_hwnd(widget) -> int:
    return user32.GetAncestor(widget.winfo_id(), 2)          # GA_ROOT


def settle(app, seconds=0.6):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update(); time.sleep(0.02)


def main(demo_game: str, ffmpeg: str | None = None) -> int:
    out = HERE
    root = NG.tk.Tk()
    root.geometry("1360x860+20+20")
    app = NG.App(root, demo_game, presets_dir=Path(tempfile.mkdtemp()) / "presets")
    app.auto_setup = False
    app.info = app.error = lambda msg: print("dialog:", msg)
    assert NG.wait_until(app, lambda: not app.loading and app.replays), "replays did not load"
    assert NG.wait_until(app, lambda: bool(app.status), 60)
    settle(app, 1.5)

    # setup window: first as a new user sees it, then after Install + ffmpeg
    app.open_setup(); settle(app, 1.5)
    grab(toplevel_hwnd(app.setup_win), out / "setup.png")
    if ffmpeg:
        (Path(demo_game) / "xinput1_3.dll").write_bytes(b"placeholder")   # the demo's "game's own" DLL
        app.setup_win.install_exporter()
        NG.G.install_ffmpeg(Path(demo_game), Path(ffmpeg))
        app.setup_win.refresh(); settle(app, 1.5)
        grab(toplevel_hwnd(app.setup_win), out / "setup_done.png")
    app.setup_win.close(); settle(app, 1)
    assert NG.wait_until(app, lambda: "full" in app.st_ffmpeg.cget("text") or not ffmpeg, 60)
    app.v["quality"].set("nvenc"); app.v["convert"].set("auto")
    app.v["output"].set(str(Path("C:/Users/You/Videos/Nauts Replay Exporter")))
    app.cc_path.set(str(Path("C:/Users/You/AppData/Local/nautsexport/closecall/moments.json")))
    app.log_text.configure(state="normal"); app.log_text.delete("1.0", "end"); app.log_text.configure(state="disabled")

    # 1 Replays: everything, then only Ayla games
    app.nb.select(app.tab_replays); settle(app, 1)
    grab(toplevel_hwnd(root), out / "replays.png")
    app.f_char.set("Ayla"); app.apply_filter(); settle(app, 1)
    grab(toplevel_hwnd(root), out / "replays_ayla.png")

    # 2 Moments: double/triple kills of the recording player with Ayla
    app.nb.select(app.tab_moments)
    app.mq_char.set("Ayla")
    for k, v in app.mq_kinds.items():
        v.set(k == "multikills")
    app.search_moments()
    assert NG.wait_until(app, lambda: not app.searching, 120)
    app.mo_tree.flush()
    app.mo_tree.set_checked(app.mo_tree.order[:4]); settle(app, 1)
    grab(toplevel_hwnd(root), out / "moments.png")

    # 3 Export
    app.nb.select(app.tab_export); settle(app, 1)
    grab(toplevel_hwnd(root), out / "export.png")
    root.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
