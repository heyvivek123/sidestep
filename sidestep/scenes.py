"""Scenes: everything a person changes for one kind of work, set in one press.

A scene names only what it sets; the rest stays as it is. What was there before is kept
while a scene is on, and comes back when it is turned off.
"""

import copy

from .config import LOOKS, pick_look

ROUTES = ("sound", "mic")
SETTINGS = ("keep_awake", "lock_together", "stay_full_screen")
PARTS = (*ROUTES, *SETTINGS, "cursor")  # the cursor last, once all is ready for it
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
                "sound": {"on": False}, "mic": {"on": True, "from": other, "to": here},
                "cursor": {"at": here, "locked": True}, "keep_awake": True}},
            {"id": "work", "name": "Work", "look": "green", "sets": {
                "sound": {"on": True, "from": here, "to": other}, "mic": {"on": False},
                "cursor": {"at": here, "locked": False}, "stay_full_screen": False}},
            {"id": "movie", "name": "Movie night", "look": "pink", "sets": {
                "sound": {"on": False}, "mic": {"on": False}, "keep_awake": True, "stay_full_screen": True}},
        ]

    def _find(self, id_):
        scene = next((s for s in self.list() if s["id"] == id_), None)
        if not scene:
            raise SceneError("That scene is no longer there.")
        return scene

    # Changing the list

    def add(self, id_):
        """A new scene that keeps everything as it is set now."""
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
        fresh = copy.deepcopy(scene)
        for key, value in changes.items():
            if key == "name":
                fresh["name"] = str(value).strip()[:40] or scene["name"]
            elif key == "look" and value in LOOKS:
                fresh["look"] = value
            elif key in PARTS:
                fresh["sets"].pop(key, None)
                if value is not None:
                    fresh["sets"][key] = self._clean(key, value)
            else:
                raise SceneError("Unknown setting.")
        self._put(fresh)

    def capture(self, id_):
        """Have a scene set what is set now."""
        self._put({**self._find(id_), "sets": self._now()})

    def _put(self, scene):
        was = self._find(scene["id"])["sets"]
        self.config["scenes"] = [scene if s["id"] == scene["id"] else s for s in self.list()]
        if self.config["scene"] and self.config["scene"]["id"] == scene["id"]:
            self._apply(scene, was)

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
        return {self.config["id"], *self.config["devices"]}

    def _clean(self, part, value):
        """A part as it is kept, after checking what came from a window."""
        if part in SETTINGS:
            return bool(value)
        if not isinstance(value, dict):
            raise SceneError("Unknown setting.")
        if part == "cursor":
            if value.get("at") not in self._computers():
                raise SceneError("That computer is no longer there.")
            return {"at": value["at"], "locked": bool(value.get("locked"))}
        if not value.get("on"):
            return {"on": False}
        ends = value.get("from"), value.get("to")
        if not set(ends) <= self._computers() or ends[0] == ends[1]:
            raise SceneError("That computer is no longer there.")
        kept = {"on": True, "from": ends[0], "to": ends[1]}
        if isinstance(value.get("volume"), (int, float)):
            kept["volume"] = min(1.0, max(0.0, float(value["volume"])))
        if part == "sound" and "keep" in value:
            kept["keep"] = bool(value["keep"])
        if part == "mic" and isinstance(value.get("device"), str):
            kept["device"] = value["device"][:200]
        return kept

    def _now(self):
        """Everything as it is set now. Only a locked cursor counts as a choice of place."""
        host, sets = self.host, {}
        for name in ROUTES:
            sets[name] = self._clean(name, host.sound.route(name))
        for key in SETTINGS:
            sets[key] = self.config[key]
        if host.locked:
            sets["cursor"] = {"at": host.active.id if host.active else self.config["id"], "locked": True}
        return sets

    def _apply(self, scene, was=None):
        """was: what this scene set before it was edited. Only what is different is set again."""
        now = self.config["scene"]
        kept, before = now["before"] if now else {}, {}
        sets = {part: scene["sets"][part] for part in PARTS if part in scene["sets"]} if scene else {}
        for part in PARTS:
            if part in sets:
                before[part] = kept[part] if part in kept else self._read(part)
            elif part in kept:
                self._restore(part, kept[part])
        self.config["scene"] = {"id": scene["id"], "before": before} if scene else None
        for part, value in sets.items():
            if was is None or part not in was or was[part] != value:
                self._set(part, value)
        self.host.settings_changed()

    def _read(self, part):
        return self.host.locked if part == "cursor" else copy.deepcopy(self.config[part])

    def _restore(self, part, value):
        if part == "cursor":
            self.host.locked = value
        else:
            self.config[part] = value
            if part in ROUTES:
                self.host.sound.update()

    def _set(self, part, value):
        if part in SETTINGS:
            self.config[part] = value
        elif part == "cursor":
            if value["at"] in self._computers():
                self.host.locked = False
                self.host.send_cursor(value["at"])
                self.host.locked = value["locked"]
        elif not value["on"] or {value["from"], value["to"]} <= self._computers():
            self.host.sound.set_route(part, value)
