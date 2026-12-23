"""Settings, this computer's identity, and the list of paired computers."""

import json
import os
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
    "appearance": "light",  # or "dark" or "system"
    "devices": {},  # host side: id -> name, token, x, y, os and per-computer options
    "hosts": {},  # guest side: id -> name, token, fingerprint, address, port
}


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
