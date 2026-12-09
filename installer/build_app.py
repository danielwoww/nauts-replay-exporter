"""Build the one-file Windows app "Nauts Replay Exporter.exe" (the GUI, no Python needed) with PyInstaller.

    python -m pip install pyinstaller        (once)
    exporter\\build.bat                       (builds exporter\\xinput1_3.dll, which the app bundles)
    python installer\\build_app.py            -> dist\\Nauts Replay Exporter.exe

The app bundles: the GUI (gui/), the nautsexport package, the exporter DLL, the close-call analysis
script and Frida (pip install frida before building; ~60 MB of the ~70 MB app), so it can read replays. Started from anywhere but its install folder it offers to install itself (gui/setup_app.py).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NAME = "Nauts Replay Exporter"


def main() -> int:
    dll = REPO / "exporter" / "xinput1_3.dll"
    if not dll.exists():
        print("exporter\\xinput1_3.dll is missing - run exporter\\build.bat first")
        return 1
    sep = ";"   # PyInstaller --add-data separator on Windows
    data = [(dll, "exporter"),
            (REPO / "analysis" / "closecall" / "closecall.py", "analysis/closecall"),
            (REPO / "analysis" / "closecall" / "names_423.json", "analysis/closecall"),
            (REPO / "analysis" / "closecall" / "frida" / "extract_cc.js", "analysis/closecall/frida"),
            (REPO / "installer" / "app.ico", "installer")]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
           "--name", NAME, "--icon", str(REPO / "installer" / "app.ico"),
           "--paths", str(REPO), "--paths", str(REPO / "gui"),
           "--distpath", str(REPO / "dist"), "--workpath", str(REPO / "build" / "pyinstaller"),
           "--specpath", str(REPO / "build"),
           "--collect-binaries", "frida", "--hidden-import", "frida",   # close calls read replays with Frida
           "--exclude-module", "frida_tools", "--exclude-module", "PIL", "--exclude-module", "numpy"]
    for src, dst in data:
        cmd += ["--add-data", f"{src}{sep}{dst}"]
    cmd.append(str(REPO / "gui" / "nauts_gui.py"))
    print(" ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd))
    r = subprocess.run(cmd, cwd=REPO)
    if r.returncode:
        return r.returncode
    exe = REPO / "dist" / f"{NAME}.exe"
    print(f"built {exe} ({exe.stat().st_size / 1e6:.1f} MB)")
    shutil.rmtree(REPO / "build" / "pyinstaller", ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
