"""What was copied lately on any of the computers. Kept in memory only."""

import io
import itertools
import time

KEEP = 30
MAX_BYTES = 50 * 1024 * 1024
PREVIEW = 400  # characters sent to the window
SMALL = 720, 1440  # pixels, for the pictures in its list


def small(png):
    """The picture for the list, which would otherwise hold up to thirty whole screens in memory, unpacked."""
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(png))
        if image.width <= SMALL[0] and image.height <= SMALL[1]:
            return png
        image = image.convert("RGBA" if image.has_transparency_data else "RGB")
        image.thumbnail(SMALL, Image.Resampling.BILINEAR, reducing_gap=2)
        out = io.BytesIO()
        image.save(out, "PNG", compress_level=1)
        return out.getvalue()
    except Exception:  # whatever is wrong with it, the browser may still know what to do
        return png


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

    def preview(self, id_):
        """The picture with that number, small. Made once, when the list is first looked at. For any thread."""
        entry = next((c for c in self.all if c["id"] == id_ and c["clip"][0] == "image"), None)
        if entry and "small" not in entry:
            entry["small"] = small(entry["clip"][1])
        return entry and entry["small"]

    def clear(self):
        self.all = []

    def state(self):
        return [{"id": c["id"], "from": c["from"], "at": c["at"],
                 "text": c["clip"][1][:PREVIEW] if c["clip"][0] == "text" else None} for c in self.all]
