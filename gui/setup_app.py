"""First-run setup for people who just want to use the app (no command line needed).

* Installing the app itself (packaged .exe only): copies it to %LOCALAPPDATA%\\Programs\\Nauts Replay Exporter,
  adds Start-menu and desktop shortcuts and an entry in Windows "Installed apps" (per user, no admin rights).
* The setup window: finds the game, installs the exporter into it and gets a video encoder (ffmpeg),
  one button per step, with a plain-language status for each.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from nautsexport import game as G

APP_NAME = "Nauts Replay Exporter"
EXE_NAME = APP_NAME + ".exe"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\NautsReplayExporter"
NO_WINDOW = 0x08000000


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / APP_NAME


def installed_exe() -> Path:
    return install_dir() / EXE_NAME


def running_installed() -> bool:
    return frozen() and Path(sys.executable).resolve() == installed_exe().resolve()


def default_output_dir() -> Path:
    """Where exported clips go by default: Videos/Nauts Replay Exporter for the packaged app, ./clips otherwise."""
    if frozen():
        return Path(os.environ.get("USERPROFILE", Path.home())) / "Videos" / APP_NAME
    return Path.cwd() / "clips"


def shortcut_paths() -> list[Path]:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    start = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / (APP_NAME + ".lnk")
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop" / (APP_NAME + ".lnk")
    return [start, desktop]


def _ps_quote(s: str | Path) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def make_shortcut(lnk: Path, target: Path, desc: str = APP_NAME) -> None:
    lnk.parent.mkdir(parents=True, exist_ok=True)
    cmd = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({_ps_quote(lnk)}); "
           f"$s.TargetPath = {_ps_quote(target)}; $s.WorkingDirectory = {_ps_quote(target.parent)}; "
           f"$s.Description = {_ps_quote(desc)}; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], check=True,
                   capture_output=True, timeout=60, creationflags=NO_WINDOW)


def _set_uninstall_entry(exe: Path, version: str) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, value in (("DisplayName", APP_NAME), ("DisplayVersion", version), ("Publisher", APP_NAME),
                            ("DisplayIcon", str(exe)), ("InstallLocation", str(exe.parent)),
                            ("UninstallString", f'"{exe}" --uninstall')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def install_app(version: str = "") -> Path:
    """Copy the running .exe to the install folder, add shortcuts and the "Installed apps" entry."""
    if not frozen():
        raise RuntimeError("only the packaged app can install itself")
    dst = installed_exe()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if Path(sys.executable).resolve() != dst.resolve():
        shutil.copyfile(sys.executable, dst)
    for lnk in shortcut_paths():
        make_shortcut(lnk, dst)
    _set_uninstall_entry(dst, version)
    return dst


def uninstall_app(remove_exporter: bool = True, log=print) -> None:
    """Remove shortcuts, the "Installed apps" entry, the exporter from the game (optional) and the app."""
    if remove_exporter:
        game = G.find_game_dir()
        if game and G.exporter_installed(game):
            if G.is_running():
                raise RuntimeError("close Awesomenauts first")
            G.uninstall_exporter(game)
            log(f"removed the exporter from {game}")
    for lnk in shortcut_paths():
        lnk.unlink(missing_ok=True)
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    d = install_dir()
    if d.exists():   # the running .exe can't delete itself: a short-lived cmd does it after we exit
        subprocess.Popen(f'cmd /c ping -n 3 127.0.0.1 >nul & rmdir /s /q "{d}"', shell=True,
                         creationflags=NO_WINDOW)


# ---------------------------------------------------------------- what the setup window shows
def check(game: Path | None) -> dict:
    """Plain-language status of the three setup steps."""
    out = {"game": game, "exporter": False, "encoder": "none", "steam": G.steam_running()}
    if game:
        out["exporter"] = G.exporter_installed(game)
        try:
            fs = G.ffmpeg_status(game)
        except Exception:                                   # noqa: BLE001
            fs = {}
        out["encoder"] = "nvenc" if fs.get("nvenc") else "x264" if fs.get("libx264") and fs.get("x264_check_exe") \
            else "mpeg"
    return out


def best_quality(encoder: str) -> str:
    return {"nvenc": "nvenc", "x264": "x264-high"}.get(encoder, "mpeg-optimal")


ENCODER_TEXT = {
    "nvenc": "Fast video encoder ready (NVIDIA graphics card): MP4 videos.",
    "x264": "Video encoder ready: MP4 videos.",
    "mpeg": "Only the game's own basic encoder (large MPEG files). Get ffmpeg for small MP4 videos.",
    "none": "-",
}


class SetupWindow(tk.Toplevel):
    """Three steps: find the game, install the exporter into it, get a video encoder."""

    def __init__(self, master, game: Path | None, on_done=None):
        super().__init__(master)
        self.title(f"{APP_NAME} - setup")
        self.resizable(False, False)
        self.transient(master)
        self.game = game
        self.on_done = on_done
        self.busy = False
        pad = {"padx": 10, "pady": 4}
        ttk.Label(self, text="Set up the exporter", font=("Segoe UI", 13, "bold")).grid(row=0, column=0, columnspan=3,
                                                                                       sticky="w", **pad)
        ttk.Label(self, text="Do the steps from top to bottom. A green check means the step is done.",
                  ).grid(row=1, column=0, columnspan=3, sticky="w", padx=10)
        self.rows = {}
        for i, (key, title) in enumerate((("game", "1. Find Awesomenauts"),
                                          ("exporter", "2. Install the exporter into the game"),
                                          ("encoder", "3. Video encoder (ffmpeg)"),
                                          ("steam", "Steam"))):
            r = 2 + i * 2
            mark = ttk.Label(self, text="…", width=2, font=("Segoe UI", 12, "bold"))
            mark.grid(row=r, column=0, sticky="n", padx=(10, 0), pady=(8, 0))
            ttk.Label(self, text=title, font=("Segoe UI", 10, "bold")).grid(row=r, column=1, sticky="w", pady=(8, 0))
            text = ttk.Label(self, text="", wraplength=460, justify="left")
            text.grid(row=r + 1, column=1, sticky="w")
            buttons = ttk.Frame(self)
            buttons.grid(row=r, column=2, rowspan=2, sticky="e", padx=10, pady=(8, 0))
            self.rows[key] = (mark, text, buttons)
        self.progress = ttk.Progressbar(self, length=460, mode="determinate")
        self.progress.grid(row=10, column=1, sticky="w", pady=(8, 0))
        self.progress.grid_remove()
        bottom = ttk.Frame(self)
        bottom.grid(row=11, column=0, columnspan=3, sticky="ew", padx=10, pady=10)
        ttk.Button(bottom, text="Close", command=self.close).pack(side="right")
        self.btn = {}
        self._button("game", "Browse...", self.browse)
        self._button("exporter", "Install", self.install_exporter)
        self._button("exporter", "Remove", self.remove_exporter)
        self._button("encoder", "Download ffmpeg", self.download)
        self._button("encoder", "Use my ffmpeg.exe...", self.pick_ffmpeg)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def _button(self, row, text, cmd):
        b = ttk.Button(self.rows[row][2], text=text, command=cmd)
        b.pack(side="left", padx=2)
        self.btn[(row, text)] = b

    def _set(self, key, ok, text):
        mark, label, _ = self.rows[key]
        mark.config(text="✔" if ok else ("!" if ok is None else "✘"),
                    foreground="#1a7f37" if ok else ("#9a6700" if ok is None else "#cf222e"))
        label.config(text=text)

    def refresh(self):
        st = check(self.game)
        self.state = st
        if st["game"]:
            self._set("game", True, f"Found: {st['game']}")
        else:
            self._set("game", False, "Not found. Click Browse and pick the Awesomenauts folder "
                                     "(Steam: right-click Awesomenauts > Manage > Browse local files).")
        if not st["game"]:
            self._set("exporter", False, "Find the game first.")
        elif st["exporter"]:
            self._set("exporter", True, "Installed. The game works normally; the exporter only acts when this "
                                        "app starts the game for an export.")
        else:
            self._set("exporter", False, "Not installed yet. Click Install (close the game first).")
        if not st["game"]:
            self._set("encoder", False, "Find the game first.")
        else:
            self._set("encoder", True if st["encoder"] in ("nvenc", "x264") else None,
                      ENCODER_TEXT[st["encoder"]] + ("" if st["encoder"] != "mpeg" else
                      " The download is about 100 MB from gyan.dev (an ffmpeg build for Windows)."))
        self._set("steam", True if st["steam"] else None,
                  "Running." if st["steam"] else "Not running. That's fine: exports still work (offline mode).")
        for (row, _), b in self.btn.items():
            b.config(state="disabled" if self.busy or (row != "game" and not st["game"]) else "normal")

    def browse(self):
        d = filedialog.askdirectory(parent=self, title="Pick the Awesomenauts folder")
        if not d:
            return
        if not (Path(d) / "Awesomenauts.exe").exists():
            messagebox.showerror(APP_NAME, "Awesomenauts.exe is not in that folder.", parent=self)
            return
        self.game = Path(d)
        self.refresh()

    def install_exporter(self):
        if G.is_running():
            messagebox.showerror(APP_NAME, "Close Awesomenauts first, then click Install again.", parent=self)
            return
        try:
            G.install_exporter(self.game)
        except (SystemExit, OSError) as e:
            messagebox.showerror(APP_NAME, f"Could not install the exporter:\n{e}", parent=self)
        self.refresh()

    def remove_exporter(self):
        if G.is_running():
            messagebox.showerror(APP_NAME, "Close Awesomenauts first.", parent=self)
            return
        if messagebox.askyesno(APP_NAME, "Remove the exporter from the game? (The game's own file is put back.)",
                               parent=self):
            G.uninstall_exporter(self.game)
            self.refresh()

    def pick_ffmpeg(self):
        f = filedialog.askopenfilename(parent=self, title="Pick ffmpeg.exe", filetypes=[("ffmpeg", "ffmpeg*.exe")])
        if f:
            try:
                G.install_ffmpeg(self.game, Path(f))
            except (SystemExit, OSError) as e:
                messagebox.showerror(APP_NAME, f"Could not use that file:\n{e}", parent=self)
            self.refresh()

    def download(self):
        if not messagebox.askyesno(APP_NAME, "Download ffmpeg (about 100 MB) from gyan.dev and set it up for the "
                                             "game's video encoder?", parent=self):
            return
        self.busy = True
        self.refresh()
        self.progress.grid(); self.progress["value"] = 0

        def prog(done, total):
            self.after(0, lambda: self.progress.config(value=100 * done / total if total else 0))

        def work():
            err = None
            try:
                G.download_ffmpeg(self.game, progress=prog)
            except BaseException as e:                       # noqa: BLE001 - shown to the user
                err = e
            self.after(0, lambda: self._downloaded(err))
        threading.Thread(target=work, daemon=True).start()

    def _downloaded(self, err):
        self.busy = False
        self.progress.grid_remove()
        if err:
            messagebox.showerror(APP_NAME, f"The download failed:\n{err}\n\nYou can also download an ffmpeg "
                                           "build yourself and use 'Use my ffmpeg.exe...'.", parent=self)
        self.refresh()

    def close(self):
        if self.busy:
            return
        self.destroy()
        if self.on_done:
            self.on_done(self.game)


def welcome_install(root: tk.Tk, version: str) -> bool:
    """Packaged app started from somewhere else (e.g. Downloads): offer to install it. True = we relaunched
    the installed copy and this process should exit."""
    if not frozen() or running_installed():
        return False
    again = installed_exe().exists()
    msg = (f"Install {APP_NAME} on this PC?\n\nIt is copied to your user folder and gets a Start-menu and desktop "
           f"shortcut. You can remove it later in Windows Settings > Apps > Installed apps.\n\n"
           f"Choose No to just run it this once.")
    if again:
        msg = f"{APP_NAME} is already installed. Replace the installed copy with this version?"
    if not messagebox.askyesno(APP_NAME, msg, parent=root):
        return False
    try:
        exe = install_app(version)
    except Exception as e:                                  # noqa: BLE001
        messagebox.showerror(APP_NAME, f"Installing failed:\n{e}\n\nThe app will run from here instead.", parent=root)
        return False
    subprocess.Popen([str(exe)], cwd=str(exe.parent))
    return True


# ---------------------------------------------------------------- the game's own icon (read from the user's install)
def game_icon(game: Path | None) -> Path | None:
    """Build an .ico from the icon resources of the user's Awesomenauts.exe (cached in %LOCALAPPDATA%); the
    app uses it for its window and taskbar button. Nothing of the game is shipped with this tool."""
    if not game or not (Path(game) / "Awesomenauts.exe").exists():
        return None
    out = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "nautsexport" / "game_icon.ico"
    if out.exists() and out.stat().st_size > 0:
        return out
    try:
        data = _exe_icon(Path(game) / "Awesomenauts.exe")
    except OSError:
        data = None
    if not data:
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return out


def _exe_icon(exe: Path) -> bytes | None:
    """The first icon group of an exe as .ico file bytes (Win32 resource API)."""
    import ctypes
    import struct
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.LoadLibraryExW.restype = wintypes.HMODULE
    k.FindResourceW.restype = wintypes.HRSRC
    k.FindResourceW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p]
    k.LoadResource.restype = wintypes.HGLOBAL
    k.LoadResource.argtypes = [wintypes.HMODULE, wintypes.HRSRC]
    k.LockResource.restype = ctypes.c_void_p
    k.LockResource.argtypes = [wintypes.HGLOBAL]
    k.SizeofResource.argtypes = [wintypes.HMODULE, wintypes.HRSRC]
    k.EnumResourceNamesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    k.FreeLibrary.argtypes = [wintypes.HMODULE]
    mod = k.LoadLibraryExW(str(exe), None, 0x2)                 # LOAD_LIBRARY_AS_DATAFILE
    if not mod:
        return None
    try:
        names = []
        cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        cb = cb_type(lambda h, t, name, p: names.append(name) or False)
        k.EnumResourceNamesW(mod, 14, cb, None)                 # RT_GROUP_ICON
        if not names:
            return None

        def res(name, rtype):
            h = k.FindResourceW(mod, name, rtype)
            if not h:
                return None
            return ctypes.string_at(k.LockResource(k.LoadResource(mod, h)), k.SizeofResource(mod, h))
        grp = res(names[0], 14)
        if not grp:
            return None
        _, _, count = struct.unpack_from("<HHH", grp, 0)
        entries, images = [], []
        for i in range(count):
            w, h, colors, _, planes, bits, size, rid = struct.unpack_from("<BBBBHHIH", grp, 6 + i * 14)
            img = res(rid, 3)                                    # RT_ICON
            if img:
                entries.append((w, h, colors, planes, bits))
                images.append(img)
        offset = 6 + 16 * len(images)
        out = struct.pack("<HHH", 0, 1, len(images))
        for (w, h, colors, planes, bits), img in zip(entries, images):
            out += struct.pack("<BBBBHHII", w, h, colors, 0, planes, bits, len(img), offset)
            offset += len(img)
        return out + b"".join(images)
    finally:
        k.FreeLibrary(mod)
