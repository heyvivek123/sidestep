"""What was copied lately on any of the computers. Kept in memory only."""

import itertools
import time

KEEP = 30
MAX_BYTES = 150 * 1024 * 1024
PREVIEW = 400  # characters sent to the window


class Copied:
    def __init__(self):
        self.all = []  # newest first: {"id", "clip", "from", "at"}
        self._ids = itertools.count(1)

    def add(self, clip, source):
        """Put a clip on top. One that is there already moves up, and keeps where it was copied."""
        old = next((c for c in self.all if c["clip"] == clip), None)
        if old:
            self.all.remove(old)
        self.all.insert(0, {"id": next(self._ids), "clip": clip, "from": old["from"] if old else source,
                            "at": time.time()})
        del self.all[KEEP:]
        while len(self.all) > 1 and sum(len(c["clip"][1]) for c in self.all) > MAX_BYTES:
            self.all.pop()

    def find(self, id_):
        return next((c["clip"] for c in self.all if c["id"] == id_), None)

    def clear(self):
        self.all = []

    def state(self):
        return [{"id": c["id"], "from": c["from"], "at": c["at"],
                 "text": c["clip"][1][:PREVIEW] if c["clip"][0] == "text" else None} for c in self.all]
