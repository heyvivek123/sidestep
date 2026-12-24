"""Low power mode of this computer: when it is on. What it holds back is decided where that happens."""

import datetime
import re

DEFAULT = {
    "on": False,  # by hand, until turned off
    "battery": False, "below": 20,  # by itself while the battery is no fuller than this many percent
    "schedule": False, "from": "22:00", "to": "07:00",  # by itself every day, by the clock of this computer
}
CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Power:
    def __init__(self, engine):
        self.engine = engine
        self._refused = set()  # reasons that the user turned it off despite, until they have passed

    @property
    def settings(self):
        return {**DEFAULT, **self.engine.config["power"]}

    def reasons(self, now=None):
        """What asks for it by itself at the moment."""
        s, battery, found = self.settings, self.engine.battery, set()
        if s["battery"] and battery and not battery["charging"] and battery["percent"] <= s["below"]:
            found.add("battery")
        if s["schedule"]:
            now = now or datetime.datetime.now().strftime("%H:%M")
            begin, end = s["from"], s["to"]
            if begin <= now < end if begin < end else now >= begin or now < end:
                found.add("schedule")
        self._refused &= found
        return found

    def why(self, now=None):
        """The reason it is on, or None while it is off."""
        found = self.reasons(now) - self._refused
        return "hand" if self.settings["on"] else next((r for r in ("battery", "schedule") if r in found), None)

    @property
    def low(self):
        return self.why() is not None

    def view(self):
        why = self.why()
        return {**self.settings, "low": why is not None, "why": why, "refused": bool(self._refused)}

    def change(self, changes):
        """Raises ValueError."""
        new = {**self.settings}
        for key, value in changes.items():
            if key in ("on", "battery", "schedule"):
                new[key] = bool(value)
            elif key == "below":
                new[key] = min(95, max(5, int(value)))
            elif key in ("from", "to") and CLOCK.fullmatch(str(value)):
                new[key] = str(value)
            else:
                raise ValueError("Enter a time, such as 22:00." if key in ("from", "to") else "Unknown setting.")
        if new["from"] == new["to"]:
            raise ValueError("Choose two different times.")
        self.engine.config["power"] = new
        if "on" in changes:
            self._refused = set() if new["on"] else self.reasons()
        else:  # what was just set applies at once
            self._refused.clear()
