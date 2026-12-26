"""The gradients of computers and scenes: those that Rybbon has, and the orbs that people make.

One that somebody made is written out in its name, so it looks the same on every computer without being sent there first:
own:<colour and how solid>@<place>,...;<light>@<strength>;<shade>@<strength>;<linear or round>;<angle>;<blend>;<swirl>;<speed>;<grain>
The window makes and draws them; see orbs.js.
"""

import functools
import re

SINCE = (0, 24)  # the first version that knows them
MOST = 24  # orbs that are kept

# Those in ui/shared.css and ui/orbs.js. Each with the colours of its light along the edge, from its head to its tail.
COLOURS = {
    "green": ("#d8f08a", "#5fd049", "#1fae3c", "#e9b36a"),
    "ember": ("#ffb27a", "#ff5a14", "#f47a34", "#9fc0dc"),
    "pink": ("#ffb3d0", "#f52c77", "#f2649b", "#f4a3c4"),
    "amber": ("#ffe88a", "#eac11c", "#e59a45", "#b9c4c9"),
    "sunset": ("#ffc79f", "#f07a48", "#c98a86", "#5d8fb8"),
    "teal": ("#c4e8ff", "#3fb0cf", "#1f8f9c", "#7fa9d8"),
    "coral": ("#ffd0a6", "#f4544a", "#f79a58", "#a9cbe4"),
    "meadow": ("#e8f7a6", "#a4d14e", "#5fae62", "#cfe3c4"),
    "lagoon": ("#c4efff", "#3f9ff0", "#4fa35a", "#a8d8e6"),
    "dusk": ("#ffb27a", "#f4583a", "#c9606e", "#8f9bc0"),
    "graphite": ("#f2f4f6", "#a6abb2", "#6d7279", "#d3d6da"),
    "violet": ("#ffc8e4", "#b07cf4", "#8f9ff8", "#f7a4ea"),
    "garnet": ("#d6ceff", "#f0503f", "#a8382f", "#e98a80"),
    "aurora": ("#ccfff3", "#46b873", "#ffc85e", "#8be0c4"),
    "citrus": ("#ffe0a0", "#ff942f", "#5aa642", "#ffc26a"),
    "pine": ("#c9ecdb", "#3f9f78", "#2f6f5b", "#8fc4ad"),
}
LOOKS = tuple(COLOURS)
_COLOUR = r"[0-9a-f]{6}@\d{1,3}"
_OWN = rf"own:[0-9a-f]{{8}}@\d{{1,3}}(?:,[0-9a-f]{{8}}@\d{{1,3}}){{1,7}};{_COLOUR};{_COLOUR};(?:linear|round)(?:;\d{{1,3}}){{5}}"
_IN_MESSAGE = re.compile(f'"({_OWN})"')


def is_own(look):
    return isinstance(look, str) and re.fullmatch(_OWN, look, re.ASCII) is not None


def is_look(look):
    return isinstance(look, str) and look in COLOURS or is_own(look)


def _stops(look):
    return [tuple(bytes.fromhex(stop[:6])) for stop in look[4:].split(";")[0].split(",")]


def colours(look):
    """Four for its light along the edge: its own from the first to the last, after the one that shines on it."""
    if look in COLOURS:
        return COLOURS[look]
    stops, light = _stops(look), look.split(";")[1][:6]
    return "#" + light, *("#" + bytes(stops[round(i * (len(stops) - 1) / 2)]).hex() for i in range(3))


@functools.lru_cache(64)
def nearest(look):
    """The one of Rybbon's that comes closest, for a computer with a version that knows no others."""
    def middle(all_):
        return [sum(c[i] for c in all_) / len(all_) for i in range(3)]

    own = middle(_stops(look))
    return min(LOOKS, key=lambda name: sum((a - b) ** 2 for a, b in zip(own, middle([bytes.fromhex(c[1:]) for c in COLOURS[name]]))))


def plain(message):
    """The text of a message, for such a computer."""
    return _IN_MESSAGE.sub(lambda m: f'"{nearest(m[1])}"', message)
