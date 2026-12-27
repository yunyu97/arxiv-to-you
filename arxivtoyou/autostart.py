"""Start with the computer, so reminders arrive without opening the app."""
import os
import plistlib
import sys
from pathlib import Path

NAME = "arXiv to you"


def command():
    if os.environ.get("APPIMAGE"):
        return [os.environ["APPIMAGE"], "--background"]
    if getattr(sys, "frozen", False):
        return [sys.executable, "--background"]
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")
    return [str(quiet if quiet.exists() else exe), str(Path(__file__).resolve().parent.parent / "run.py"), "--background"]


def set_enabled(on):
    cmd = command()
    if sys.platform == "win32":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            if on:
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, " ".join(f'"{c}"' if " " in c or "\\" in c else c for c in cmd))
            else:
                try:
                    winreg.DeleteValue(k, NAME)
                except FileNotFoundError:
                    pass
        return
    if sys.platform == "darwin":
        f = Path.home() / "Library/LaunchAgents/io.github.arxivtoyou.plist"
        data = plistlib.dumps({"Label": "io.github.arxivtoyou", "ProgramArguments": cmd, "RunAtLoad": True})
    else:
        f = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart/arxiv-to-you.desktop"
        data = ("[Desktop Entry]\nType=Application\nName=arXiv to you\nExec="
                + " ".join(f'"{c}"' for c in cmd) + "\n").encode()
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    else:
        f.unlink(missing_ok=True)
