"""Scenes: where sound and the microphone go for one kind of work, set in one press.

A scene names only what it sets; the rest stays as it is. What was there before is kept
while a scene is on, and comes back when it is turned off.
"""

from .config import pick_look
from .looks import is_look

PARTS = ("sound", "mic")
KEPT = ("on", "from", "to", "device", "without")  # what a scene changes; how loud it is stays as the person has it
MOST = 12


class SceneError(Exception):
    pass


class Scenes:
    def __init__(self, host):
        self.host, self.config = host, host.config

    def list(self):
        if self.config["scenes"] is None and self.config["devices"]:
            self.config["scenes"] = self._examples()
        return self.config["scenes"] or []

    def state(self):
        now = self.config["scene"]
        return {"scenes": self.list(), "scene": now["id"] if now else None}

    def _examples(self):
        """Something to start from, for this computer and the first one paired with it."""
        here, other = self.config["id"], next(iter(self.config["devices"]))
        return [
            {"id": "call", "name": "Call", "look": "ember", "sets": {
                "sound": {"on": True, "from": here, "to": other}, "mic": {"on": True, "from": other, "to": here}}},
            {"id": "work", "name": "Work", "look": "green", "sets": {
                "sound": {"on": True, "from": here, "to": other}, "mic": {"on": False}}},
            {"id": "movie", "name": "Movie night", "look": "pink", "sets": {
                "sound": {"on": True, "from": other, "to": here}, "mic": {"on": False}}},
        ]

    def _find(self, id_):
        scene = next((s for s in self.list() if s["id"] == id_), None)
        if not scene:
            raise SceneError("That scene is no longer there.")
        return scene

    # Changing the list

    def add(self, id_):
        """A new scene that keeps the sound as it is set now."""
        scenes = self.list()
        if not isinstance(id_, str) or not 0 < len(id_) <= 40 or any(s["id"] == id_ for s in scenes):
            raise SceneError("That scene could not be added. Try again.")
        if len(scenes) >= MOST:
            raise SceneError(f"There is room for {MOST} scenes. Remove one first.")
        names = {s["name"] for s in scenes}
        name = next(n for n in ("New scene", *(f"New scene {i}" for i in range(2, MOST + 2))) if n not in names)
        self.config["scenes"] = [*scenes, {
            "id": id_, "name": name, "look": pick_look([s["look"] for s in scenes]), "sets": self._now()}]

    def change(self, id_, changes):
        """changes: a new name, look, or what it sets for some parts (None: leave that part alone)."""
        scene = self._find(id_)
        if not isinstance(changes, dict):
            raise SceneError("That is not possible right now.")
        fresh = {**scene, "sets": dict(scene["sets"])}
        for key, value in changes.items():
            if key == "name":
                fresh["name"] = str(value).strip()[:40] or scene["name"]
            elif key == "look" and is_look(value):
                fresh["look"] = value
            elif key in PARTS:
                fresh["sets"].pop(key, None)
                if value is not None:
                    fresh["sets"][key] = self._clean(value)
            else:
                raise SceneError("Unknown setting.")
        self._put(fresh)

    def _put(self, scene):
        was = self._find(scene["id"])["sets"]
        self.config["scenes"] = [scene if s["id"] == scene["id"] else s for s in self.list()]
        if scene["sets"] != was and self.config["scene"] and self.config["scene"]["id"] == scene["id"]:
            self._apply(scene)

    def remove(self, id_):
        self._find(id_)
        if self.config["scene"] and self.config["scene"]["id"] == id_:
            self._apply(None)
        self.config["scenes"] = [s for s in self.list() if s["id"] != id_]

    def use(self, id_):
        """Turn a scene on, or with None the one that is on off."""
        self._apply(self._find(id_) if id_ is not None else None)

    # What a scene sets

    def _computers(self):
        return [self.config["id"], *self.config["devices"]]

    def _clean(self, value):
        """A part as it is kept, after checking what came from a window."""
        if not isinstance(value, dict):
            raise SceneError("Unknown setting.")
        if not value.get("on"):
            return {"on": False}
        ends = value.get("from"), value.get("to")
        if any(end not in self._computers() for end in ends) or ends[0] == ends[1]:
            raise SceneError("That computer is no longer there.")
        return {"on": True, "from": ends[0], "to": ends[1]}

    def _now(self):
        return {part: self._clean(self.host.sound.route(part)) for part in PARTS}

    def _apply(self, scene):
        """Turn on a scene, or none, giving back what the one before it changed."""
        now, sound = self.config["scene"], self.host.sound
        kept, before = now["before"] if now else {}, {}
        for part in PARTS:
            if scene and part in scene["sets"]:
                before[part] = kept[part] if part in kept else {key: sound.route(part)[key] for key in KEPT}
            elif part in kept:
                self.config[part] = {**self.config[part], **kept[part]}
                sound.update()
        self.config["scene"] = {"id": scene["id"], "before": before} if scene else None
        for part in before:
            value = scene["sets"][part]
            if not value["on"] or value["from"] in self._computers() and value["to"] in self._computers():
                sound.set_route(part, value)
        self.host.settings_changed()
