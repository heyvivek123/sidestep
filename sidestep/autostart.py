"""Start with the computer: a login item that opens Sidestep in the background."""

import os
import plistlib
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AGENT = Path.home() / "Library/LaunchAgents/com.sidestep.app.plist"


def _command():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--hidden"]
    return [sys.executable, "-m", "sidestep", "--hidden"]


def _linux_entry():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / "sidestep.desktop"


def is_enabled():
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, "Sidestep")
                return True
        except FileNotFoundError:
            return False
    return (AGENT if sys.platform == "darwin" else _linux_entry()).exists()


def set_enabled(on):
    if sys.platform == "win32":
        import subprocess
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if on:
                winreg.SetValueEx(key, "Sidestep", 0, winreg.REG_SZ, subprocess.list2cmdline(_command()))
            elif is_enabled():
                winreg.DeleteValue(key, "Sidestep")
        return
    path = AGENT if sys.platform == "darwin" else _linux_entry()
    if not on:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        command = _command()
        bundle = Path(command[0]).parents[2]
        if bundle.suffix == ".app":  # open it as an app so its permissions apply
            command = ["/usr/bin/open", "-g", "-a", str(bundle), "--args", "--hidden"]
        path.write_bytes(plistlib.dumps(
            {"Label": "com.sidestep.app", "ProgramArguments": command, "RunAtLoad": True}))
    else:
        command = " ".join(f'"{part}"' for part in _command())
        path.write_text(f"[Desktop Entry]\nType=Application\nName=Sidestep\nExec={command}\n")
