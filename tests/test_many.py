"""Six Rybbon engines on one desk, and computers with several monitors. The hand, monitors and system are played here."""

import itertools
import os
import time

import pytest

from sidestep import protocol
from sidestep.config import Config
from sidestep.engine import Engine

PORT = 27150 + 1000 * int(os.environ.get("TEST_SIDE", 0))  # another number for each part, to run them at the same time
_ports = itertools.count(PORT)


def wait(check, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(.01)
    raise AssertionError("timed out")


class Desktop:
    """A computer with these monitors, each (left, top, width, height), and a cursor that cannot leave them."""

    autorepeats, os_name = True, "windows"

    def __init__(self, *monitors):
        self.monitors, self.emit = list(monitors), None
        left, top, width, height = monitors[0]
        self.at = left + width // 2, top + height // 2
        self.events, self.text, self.token, self.held, self.stray = [], None, 0, False, []

    def __getattr__(self, name):
        if name.startswith("_") or name in ("snip", "extra_screen", "virtual_camera", "webcam", "webcams", "camera", "forget_camera"):
            raise AttributeError(name)
        return lambda *a: None

    def screens(self):
        return self.monitors

    def screen(self):
        left, top = min(m[0] for m in self.monitors), min(m[1] for m in self.monitors)
        return (left, top, max(m[0] + m[2] for m in self.monitors) - left, max(m[1] + m[3] for m in self.monitors) - top)

    def on_monitor(self, x, y):
        return any(l <= x < l + w and t <= y < t + h for l, t, w, h in self.monitors)

    def _nearest(self, x, y):
        spots = [(min(max(x, l), l + w - 1), min(max(y, t), t + h - 1)) for l, t, w, h in self.monitors]
        return min(spots, key=lambda s: (s[0] - x) ** 2 + (s[1] - y) ** 2)

    def cursor(self):
        return self.at

    def _put(self, x, y):
        if not self.on_monitor(x, y):
            self.stray.append((x, y))
        self.at = self._nearest(x, y)

    warp = move = _put

    def grab(self, emit):
        self.emit = emit
        return True

    def ungrab(self):
        self.emit = None

    def still_grabbed(self):
        return bool(self.emit)

    def buttons_down(self):
        return self.held

    def button(self, name, down):
        self.events.append(("button", name, down))

    def key(self, name, down):
        self.events.append(("key", name, down))

    def scroll(self, dx, dy):
        self.events.append(("scroll", dx, dy))

    def watch_shortcuts(self, emit):
        self.shortcut = emit
        return lambda: None

    def clipboard_token(self):
        return self.token

    def get_clipboard(self):
        return self.text

    def set_clipboard(self, text):
        self.text, self.token = text, self.token + 1

    def hand(self, dx, dy):
        """The person moves the mouse of this computer."""
        if self.emit:
            self.emit("motion", dx, dy)
        else:
            x, y = self.at[0] + dx, self.at[1] + dy
            if not self.on_monitor(x, y):  # it stays on the monitor where it is
                left, top, width, height = next(m for m in self.monitors if m[0] <= self.at[0] < m[0] + m[2] and m[1] <= self.at[1] < m[1] + m[3])
                x, y = min(max(x, left), left + width - 1), min(max(y, top), top + height - 1)
            self.at = x, y


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Makes a main computer, and one more for each other place on the desk."""
    monkeypatch.setattr(protocol, "DISCOVERY_PORT", next(_ports) + 500)
    engines = []

    def make(main, others):
        port = next(_ports)
        for number, monitors in enumerate([main, *others.values()]):
            config = Config(tmp_path / str(number))
            config.data.update(role="guest" if number else "host", port=port if not number else next(_ports), name=f"Computer {number}")
            engine = Engine(config, Desktop(*monitors))
            engine.start()
            engines.append(engine)
        host = engines[0]
        for number, (place, guest) in enumerate(zip(others, engines[1:]), 1):
            host.do("start_pairing", {})
            guest.do("pair", {"address": "127.0.0.1", "code": host.do("state", {})["code"], "port": port})
            wait(lambda: len(host.role.links) == number)
            host.do("move_device", {"id": guest.config["id"], "x": place[0], "y": place[1]})
        return engines
    yield make
    for engine in reversed(engines):
        engine.stop()


def active(host):
    return host.role.active.id if host.role.active else None


def push(host, dx, dy, until, timeout=3):
    """Move that way as a hand does, until the cursor has got there."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if until():
            return True
        host.backend.hand(dx, dy)
        time.sleep(.004)
    return False


PLAIN = [(0, 0, 1920, 1080)]
STEPS = {"right": (90, 0), "left": (-90, 0), "down": (0, 90), "up": (0, -90)}


def test_six_computers(desk):
    # 1 2
    # M 3 4
    # 5
    engines = desk(PLAIN, {(0, -1): [(0, 0, 1470, 956)], (1, -1): PLAIN, (1, 0): [(0, 0, 2560, 1440)],
                           (2, 0): [(0, 0, 1366, 768)], (0, 1): [(0, 0, 3840, 2160)]})
    host, *guests = engines
    ids = [None, *(g.config["id"] for g in guests)]
    wait(lambda: len({e.config["look"] for e in engines}) == 6)
    for direction, there in (("up", 1), ("right", 2), ("down", 3), ("right", 4), ("left", 3), ("left", 0), ("down", 5), ("up", 0),
                             ("right", 3), ("up", 2), ("left", 1), ("down", 0)):
        assert push(host, *STEPS[direction], lambda: active(host) == ids[there]), (direction, there)
        if there:
            # Keys and clicks arrive there, and nowhere else.
            for e in guests:
                e.backend.events.clear()
            for event in (("key", "KeyA", True), ("key", "KeyA", False), ("button", "left", True), ("button", "left", False)):
                host.backend.emit(*event)
            wait(lambda: len(guests[there - 1].backend.events) == 4)
            assert not any(e.backend.events for e in guests if e is not guests[there - 1])
        # Away from the edge, in the middle of that screen.
        back = {"left": "right", "right": "left", "up": "down", "down": "up"}[direction]
        for _ in range(4):
            host.backend.hand(*(-v for v in STEPS[back]))
        time.sleep(.03)
        assert active(host) == ids[there]
    assert not any(e.backend.stray for e in engines)


def test_a_corner_leads_to_whatever_is_there(desk):
    host, above = desk(PLAIN, {(0, -1): PLAIN})
    for x in (0, 1919):
        host.backend.at = x, 500
        assert push(host, 0, -90, lambda: active(host))
        assert push(host, 0, 90, lambda: active(host) is None)
        assert abs(host.backend.at[0] - x) < 2
    host.do("set_setting", {"key": "ignore_corners", "value": True})
    host.backend.at = 1919, 500
    assert not push(host, 0, -90, lambda: active(host), .5)
    host.backend.at = 1800, 500
    assert push(host, 0, -90, lambda: active(host))


def test_keys_that_switch_between_six(desk):
    host, *guests = desk(PLAIN, {(x, 0): PLAIN for x in (-2, -1, 1, 2, 3)})
    ids = list(host.config["devices"])
    for digit in (2, 6, 4, 3, 5):
        host.backend.shortcut(digit)
        wait(lambda: active(host) == ids[digit - 2])
        wait(lambda: sum(g.role.controlled_by is not None for g in guests) == 1)
    host.backend.shortcut(1)
    wait(lambda: active(host) is None and not any(g.role.controlled_by for g in guests))


def test_what_is_copied_reaches_all_six(desk):
    engines = desk(PLAIN, {(x, 0): PLAIN for x in (-2, -1, 1, 2, 3)})
    for number, engine in enumerate(engines):
        engine.backend.set_clipboard(f"from {number}")
        wait(lambda: all(e.backend.text == f"from {number}" for e in engines), 8)
    time.sleep(1)
    tokens = [e.backend.token for e in engines]
    time.sleep(1.5)
    assert tokens == [e.backend.token for e in engines]  # it does not go around in circles


def test_one_of_six_goes_away(desk):
    host, *guests = desk(PLAIN, {(x, 0): PLAIN for x in (-2, -1, 1, 2, 3)})
    ids = [g.config["id"] for g in guests]
    host.do("switch", {"id": ids[3]})
    host.loop.call_soon_threadsafe(host.role.links[ids[2]].connection.writer.close)  # not the one with the cursor
    wait(lambda: ids[2] not in host.role.links)
    assert active(host) == ids[3]
    # The next one on that side is reached past the gap.
    assert push(host, -90, 0, lambda: active(host) is None)
    wait(lambda: ids[2] in host.role.links, 8)  # and it comes back by itself
    host.do("switch", {"id": ids[2]})
    host.loop.call_soon_threadsafe(host.role.links[ids[2]].connection.writer.close)
    wait(lambda: active(host) is None)
    assert not host.backend.emit


def test_the_main_computer_changes_among_six(desk):
    engines = desk(PLAIN, {(0, -1): PLAIN, (1, -1): PLAIN, (1, 0): PLAIN, (2, 0): PLAIN, (0, 1): PLAIN})
    for new in (4, 2, 0):
        old = next(e for e in engines if e.config["role"] == "host")
        places = {None: (0, 0), **{i: (d["x"], d["y"]) for i, d in old.config["devices"].items()}}
        places[old.config["id"]] = places.pop(None)
        main = engines[new]
        old.do("set_main", {"id": main.config["id"]})
        wait(lambda: main.role and main.config["role"] == "host" and len(main.role.links) == 5, 25)
        ox, oy = places[main.config["id"]]
        now = {i: (d["x"], d["y"]) for i, d in main.config["devices"].items()}
        assert now == {i: (x - ox, y - oy) for i, (x, y) in places.items() if i != main.config["id"]}
        for id_ in now:
            main.do("switch", {"id": id_})
            wait(lambda: active(main) == id_)
        main.do("switch", {})
        wait(lambda: all(not e.handover._task or e.handover._task.done() for e in engines), 30)


# Three monitors side by side, not level, as (left, top, width, height), and one above the others.
UNEVEN = [(0, 0, 1920, 1080), (1920, 300, 1280, 720), (-1080, -400, 1080, 1920)]
STACKED = [(0, 0, 2560, 1440), (400, -1080, 1920, 1080)]


@pytest.mark.parametrize("monitors", [UNEVEN, STACKED])
def test_every_outer_edge_of_several_monitors_leads_on(desk, monitors):
    """On the main computer and on another, from each monitor, in each direction in which there is no other monitor."""
    host, *guests = desk(monitors, {(1, 0): monitors, (-1, 0): monitors, (0, 1): monitors, (0, -1): monitors})
    device = {(d["x"], d["y"]): i for i, d in host.config["devices"].items()}
    ways = {"right": (1, 0), "left": (-1, 0), "down": (0, 1), "up": (0, -1)}
    failed = []
    for left, top, width, height in monitors:
        for part in (.2, .5, .8):
            for name, (dx, dy) in ways.items():
                edge = (left + width * part if dx == 0 else left + (width - 1 if dx > 0 else 0),
                        top + height * part if dy == 0 else top + (height - 1 if dy > 0 else 0))
                if host.backend.on_monitor(edge[0] + 2 * dx, edge[1] + 2 * dy):
                    continue  # the next monitor is there
                host.do("switch", {})
                host.backend.at = left + width * part, top + height * part
                time.sleep(.12)
                if not push(host, 90 * dx, 90 * dy, lambda: active(host) == device[dx, dy], 1):
                    failed.append(("main", (left, top), part, name))
                    continue
                guest = next(g for g in guests if g.config["id"] == device[dx, dy])
                time.sleep(.03)
                assert guest.backend.on_monitor(*guest.backend.at)
                if not push(host, -90 * dx, -90 * dy, lambda: active(host) is None, 1):
                    failed.append(("back", (left, top), part, name))
    assert not failed
    assert not host.backend.stray and not any(g.backend.stray for g in guests)
