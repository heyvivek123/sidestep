"""Settings, this computer's identity, and the list of paired computers."""

import json
import os
import random
import socket
import sys
import tempfile
import uuid
from pathlib import Path

DEFAULTS = {
    "role": None,  # "host" owns the mouse and keyboard; "guest" is controlled
    "port": 24850,
    "edge_delay_ms": 60,
    "clipboard": True,
    "share_screen": True,  # whether the others may look at this screen
    "screen_scaled": False,  # host side: whether the extra screen has had its first scale; see second.py
    "keep_awake": False,  # host side, like the three below; it tells the guests
    "lock_together": False,
    "stay_full_screen": False,
    "ignore_corners": False,
    "edge_light": True,  # the light when the cursor crosses
    "auto_update": True,  # install new versions once nothing is in use
    "power": {},  # when this computer saves energy; see power.py
    "scenes": None,  # host side: see scenes.py. None until there is a computer to make examples for
    "scene": None,  # the one that is on, and what was set before
    "appearance": "light",  # or "dark" or "system"
    "sound": {},  # host side: which computer's sound plays where; see sound.py
    "mic": {},
    "earphones": {},  # host side: computer id -> names of those that were in it when it was last seen
    "own_earphones": {},  # host side: computer id -> the device there that is earphones, though the system does not say so
    "camera": {},  # host side: whose camera is used where; see webcam.py
    "devices": {},  # host side: id -> name, token, x, y, os and per-computer options
    "hosts": {},  # guest side: id -> name, token, fingerprint, address, port
}


# The gradients in ui/app.css. Every computer gets its own and keeps it.
LOOKS = ("green", "ember", "pink", "amber", "sunset", "teal", "coral", "meadow",
         "lagoon", "dusk", "graphite", "violet", "garnet", "aurora", "citrus", "pine")


def pick_look(used):
    """A random gradient nobody uses, or one of the least used when all are taken."""
    used = list(used)
    fewest = min(map(used.count, LOOKS))
    return random.choice([look for look in LOOKS if used.count(look) == fewest])


# What the main computer keeps for each of the others about its mouse and keys.
OPTIONS = ("speed", "scroll_speed", "swap_ctrl_meta", "invert_scroll")
GRID = 3  # computers sit on a grid from -3 to 3 around the main one


def free_spot(devices, wanted=None):
    """That spot if nobody is there, or else the closest free one next to the main computer."""
    taken = {(d["x"], d["y"]) for d in devices.values()} | {(0, 0)}
    cells = [(x, y) for x in range(-GRID, GRID + 1) for y in range(-GRID, GRID + 1)]
    free = [cell for cell in cells if cell not in taken]
    if wanted in free:
        return wanted
    # Closest first; prefer the same row, then the right-hand side.
    return min(free, key=lambda c: (abs(c[0]) + abs(c[1]), abs(c[1]), -c[0]))


def config_dir():
    if os.environ.get("SIDESTEP_HOME"):
        return Path(os.environ["SIDESTEP_HOME"])
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Sidestep"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Sidestep"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "sidestep"


class Config:
    def __init__(self, directory=None):
        self.dir = Path(directory or config_dir())
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.dir / "config.json"
        self.data = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            try:
                self.data.update(json.loads(self.path.read_text("utf-8")))
            except ValueError:
                # Keep the damaged file for inspection and start clean.
                self.path.replace(self.dir / "config.damaged.json")
        self.data.setdefault("id", uuid.uuid4().hex)
        self.data.setdefault("name", socket.gethostname().removesuffix(".local") or "Computer")
        self.data.setdefault("look", pick_look([]))
        for paired, used in ((self.data["devices"], [self.data["look"]]), (self.data["hosts"], [])):
            used += [p["look"] for p in paired.values() if "look" in p]
            for p in paired.values():  # paired before gradients were kept
                if "look" not in p:
                    p["look"] = pick_look(used)
                    used.append(p["look"])
        self.save()

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        # mkstemp creates the file readable only by this user; it holds pairing tokens.
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix="config-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)
