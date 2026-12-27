"""Sound between two engines, with made-up devices in place of real ones."""

import array
import asyncio
import base64
import math
import random
import threading
import time

import pytest

from sidestep import audio, protocol, sound
from sidestep.audio import FRAME, MS, Buffer, SoundError
from sidestep.config import LOOKS, Config
from sidestep.engine import Engine, UserError


class Backend:
    os_name = "windows"
    autorepeats = False

    def problem(self): return None
    def screen(self): return (0, 0, 1000, 800)
    def cursor(self): return (500, 400)
    def still_grabbed(self): return True
    def clipboard_token(self): return 0
    def get_clipboard(self): return None
    def get_image(self): return None
    def clipboard_is_secret(self): return False
    def keep_awake(self, on): pass
    def battery(self): return None
    def watch_shortcuts(self, emit): return lambda: None


def wait(check, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(0.02)
    raise AssertionError("timed out")


@pytest.fixture
def devices(monkeypatch):
    opened = []

    class Fake:
        def __init__(self, on_stop):
            if self.problem:
                raise self.problem
            self.on_stop, self.closed = on_stop, False
            opened.append(self)

        def close(self):
            self.closed = True

    class Player(Fake):
        problem = None

        def __init__(self, what, volume, ears, on_stop):
            self.what, self.volume, self.ears, self.heard = what, volume, ears, bytearray()
            super().__init__(on_stop)

        def push(self, data):
            self.heard += data

    class Capture(Fake):
        problem = None

        def __init__(self, what, keep, microphone, emit, on_stop):
            self.what, self.keep, self.microphone, self.emit = what, keep, microphone, emit
            super().__init__(on_stop)

    monkeypatch.setattr(audio, "Player", Player)
    monkeypatch.setattr(audio, "Capture", Capture)
    monkeypatch.setattr(audio, "devices", lambda: (["Built-in", "Earphones"], {"leaks": False, "others": []}))
    opened_now = lambda kind: [d for d in opened if isinstance(d, kind) and not d.closed]
    return type("Devices", (), {"Player": Player, "Capture": Capture, "open": staticmethod(opened_now)})


def engine(directory, **settings):
    config = Config(directory)
    config.data.update(settings)
    e = Engine(config, Backend())
    e.start()
    return e


@pytest.fixture
def three(tmp_path, monkeypatch, devices):
    """A host with two guests."""
    monkeypatch.setattr(protocol, "DISCOVERY_PORT", 24961)
    host = engine(tmp_path / "h", role="host", port=24960, name="Host")
    guests = []
    for name in ("One", "Two"):
        guest = engine(tmp_path / name, role="guest", port=24960, name=name)
        guests.append(guest)
        host.do("start_pairing", {})
        guest.do("pair", {"address": "127.0.0.1", "code": host.do("state", {})["code"]})
    wait(lambda: all(d["online"] for d in host.do("state", {})["devices"]))
    yield host, *guests
    for e in (*guests, host):
        e.stop()


def ident(e):
    return e.config["id"]


def route(e, name="sound"):
    return e.do("state", {})["sound"][name]


def check_flow(devices, what):
    wait(lambda: devices.open(devices.Capture) and devices.open(devices.Player))
    [capture], [player] = devices.open(devices.Capture), devices.open(devices.Player)
    assert capture.what == player.what == what
    sent = random.randbytes(10 * MS)
    for _ in range(5):
        capture.emit(sent)
        time.sleep(0.01)
    wait(lambda: bytes(player.heard).endswith(sent * 5))
    return capture, player


def test_every_direction(three, devices):
    host, one, two = three
    for source, target in ((host, one), (one, host), (one, two)):
        host.do("set_sound", {"name": "sound", "changes": {"from": ident(source), "to": ident(target), "on": True}})
        wait(lambda: route(host)["status"] == "live")
        wait(lambda: len(devices.open(devices.Capture)) == 1)
        check_flow(devices, "system")
        host.do("set_sound", {"name": "sound", "changes": {"on": False}})
        wait(lambda: not devices.open(devices.Capture) and not devices.open(devices.Player))
    assert route(host)["status"] == "off"


def test_both_ends_can_draw_the_sound(three, devices):
    host, one, two = three
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})
    capture, _ = check_flow(devices, "system")
    capture.emit(b"abcd" * 5000)
    ends = base64.b64encode(b"abcd" * 2048).decode()
    wait(lambda: host.waves() == one.waves() == {"sound": ends, "mic": ""})
    assert two.waves() == {"sound": "", "mic": ""}
    wait(lambda: host.waves()["sound"] == "")  # quiet again


def test_choosing_gradients(three):
    host, one, two = three
    looks = lambda e: {c["id"]: c["look"] for c in e.do("state", {})["sound"]["computers"]}
    wait(lambda: all(e.do("state", {})["sound"] for e in three))
    before = looks(host)
    host.do("set_look", {"id": ident(one), "look": before[ident(two)]})  # taken, so they trade
    after = {**before, ident(one): before[ident(two)], ident(two): before[ident(one)]}
    assert looks(host) == after
    wait(lambda: looks(one) == looks(two) == after)
    wait(lambda: one.do("state", {})["look"] == after[ident(one)])

    free = next(look for look in LOOKS if look not in after.values())
    two.do("set_look", {"look": free})  # from the computer itself
    wait(lambda: looks(host)[ident(two)] == free == two.do("state", {})["look"])

    free = next(look for look in LOOKS if look not in looks(host).values())
    host.do("set_look", {"look": free})  # the main computer
    wait(lambda: one.do("state", {})["hosts"][0]["look"] == free)
    with pytest.raises(UserError):
        host.do("set_look", {"look": "plaid"})


def test_response_times(three):
    host, one, _ = three
    delays = lambda: next(d["delays"] for d in host.do("state", {})["devices"] if d["id"] == ident(one))
    wait(lambda: len(delays()) >= 2)
    assert all(0 <= v < 1000 for v in delays())


def test_microphone_and_sound_together(three, devices):
    host, one, _ = three
    host.do("set_sound", {"name": "mic", "changes": {"on": True}})
    capture, _ = check_flow(devices, "mic")
    assert (route(host, "mic")["from"], route(host, "mic")["to"]) == (ident(one), ident(host))
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})
    wait(lambda: len(devices.open(devices.Capture)) == 2)
    assert not capture.closed  # one route leaves the other alone


def test_choosing_a_microphone(three, devices):
    host, one, _ = three
    listed = lambda e: {c["id"]: c["microphones"] for c in e.do("state", {})["sound"]["computers"]}
    wait(lambda: listed(host)[ident(one)] == listed(host)[ident(host)] == ["Built-in", "Earphones"])
    host.do("set_sound", {"name": "mic", "changes": {"on": True}})
    capture, _ = check_flow(devices, "mic")
    assert capture.microphone == ""
    wait(lambda: one.do("state", {})["sound"])
    one.do("set_sound", {"name": "mic", "changes": {"device": "Built-in"}})  # while it is live
    wait(lambda: capture.closed)
    capture, _ = check_flow(devices, "mic")
    assert capture.microphone == "Built-in"
    host.do("set_sound", {"name": "mic", "changes": {"from": ident(host)}})  # another computer's list
    assert route(host, "mic")["device"] == ""
    host.do("set_sound", {"name": "mic", "changes": {"device": "Earphones"}})
    wait(lambda: any(c.microphone == "Earphones" for c in devices.open(devices.Capture)))


def test_a_cable_as_main_output_is_noticed_and_changed(three, devices, monkeypatch):
    host, one, _ = three
    through = []

    def choose(name):
        if name != "Speakers":
            raise SoundError(f"{name} is not connected.")
        through.append(name)
    monkeypatch.setattr(audio, "devices", lambda: (["Built-in"], {"leaks": not through, "others": ["Speakers"]}))
    monkeypatch.setattr(audio, "play_through", choose)
    monkeypatch.setattr(sound, "LOOK", 0.1)
    leaks = lambda e, of: {c["id"]: c["outputs"]["leaks"] for c in e.do("state", {})["sound"]["computers"]}[ident(of)]
    wait(lambda: one.do("state", {})["sound"] and leaks(one, host) and leaks(host, one), 8)
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})
    capture, _ = check_flow(devices, "system")
    with pytest.raises(UserError, match="Old is not connected"):
        host.do("set_output", {"id": ident(host), "name": "Old"})
    assert not capture.closed
    one.do("set_output", {"id": ident(host), "name": "Speakers"})  # the host's, from a guest
    wait(lambda: not leaks(host, host) and not leaks(host, one))  # the made-up devices are shared
    wait(lambda: capture.closed)  # what is muted depends on it
    wait(lambda: route(host)["status"] == "live")
    check_flow(devices, "system")
    through.clear()
    host.do("set_output", {"id": ident(one), "name": "Speakers"})  # a guest's
    wait(lambda: through == ["Speakers"])


@pytest.fixture
def ears(three):
    """ears(engine, names) puts earphones in a computer and takes out what it had."""
    host, *_ = three

    def move(e, *names):
        outputs = {"leaks": False, "others": ["Speakers", *names], "earphones": sorted(names)}
        if e is host:
            tell = lambda: host.role.sound.heard_of(ident(host), ["Built-in"], outputs)
        else:
            tell = lambda: e.role.sessions[ident(host)].send("microphones", names=["Built-in"], outputs=outputs)
        e.loop.call_soon_threadsafe(tell)
        wait(lambda: host.config["earphones"].get(ident(e)) == sorted(names))
    for e in three:
        move(e)
    return move


def goes(host):
    """Where the sound goes, by the names of the computers: None while each plays its own."""
    now = route(host)
    names = {c["id"]: c["name"] for c in host.do("state", {})["sound"]["computers"]}
    return (names[now["from"]], names[now["to"]]) if now["on"] else None


def set_sound(e, **changes):
    e.do("set_sound", {"name": "sound", "changes": changes})


def test_sound_follows_the_earphones(three, devices, ears):
    host, one, two = three
    ears(one, "Wired")
    ears(one)
    assert goes(host) is None  # only when asked to
    set_sound(host, follow=True)
    assert goes(host) is None
    ears(one, "Wired")
    assert goes(host) == ("Host", "One")
    check_flow(devices, "system")
    ears(one)
    assert goes(host) is None
    ears(host, "Headset")
    assert goes(host) == ("One", "Host")
    ears(two, "Buds")  # a third computer: heard there is the one that was heard last
    assert goes(host) == ("One", "Two")
    ears(host)  # not the ones in use
    assert goes(host) == ("One", "Two")
    ears(two)
    assert goes(host) is None and not route(host)["without"]
    # What was on before comes back as it was.
    set_sound(host, on=True, **{"from": ident(two), "to": ident(host)}, volume=0.5, keep=True)
    ears(one, "Wired")
    assert goes(host) == ("Two", "One")
    ears(one)
    assert goes(host) == ("Two", "Host") and route(host)["volume"] == 0.5 and route(host)["keep"]
    ears(host, "Headset")
    ears(host)
    assert goes(host) == ("Two", "Host")
    # The microphone goes its own way.
    assert not route(host, "mic")["on"]


def test_the_sound_comes_out_of_the_earphones(three, devices, ears):
    """Also when the computer they are in plays through its screen."""
    host, one, _ = three
    through = lambda: [p.ears for p in devices.open(devices.Player)]
    set_sound(host, on=True, **{"from": ident(host), "to": ident(one)})
    wait(lambda: through() == [[]])
    ears(one, "Wired")
    assert through() == [[]]  # nobody asked for the earphones
    set_sound(host, follow=True)
    wait(lambda: through() == [["Wired"]])
    ears(host, "Headset")  # the main computer plays by itself
    wait(lambda: through() == [["Headset"]])
    ears(host)
    wait(lambda: through() == [["Wired"]])
    ears(one, "Wired", "Buds")
    wait(lambda: through() == [["Buds", "Wired"]])
    check_flow(devices, "system")
    set_sound(host, follow=False, on=True)
    wait(lambda: through() == [[]])


def test_which_device_the_earphones_are():
    class Library:
        class Devices:
            get_playbacks = staticmethod(lambda: [{"name": "Screen", "id": 1}, {"name": "Wired", "id": 2}])
    main = "Screen"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(audio, "_outputs", lambda ma: [(name, b"", name == main) for name in ("Screen", "Wired")])
        assert audio._ears(Library, ["Wired"]) == 2
        assert audio._ears(Library, []) is None and audio._ears(Library, ["Gone"]) is None
        main = "Wired"
        assert audio._ears(Library, ["Wired"]) is None  # the system's own way, which also moves along with it


def test_a_choice_by_hand_stays_until_earphones_move(three, ears):
    host, one, two = three
    wait(lambda: one.do("state", {})["sound"])
    set_sound(one, follow=True)  # from another computer
    wait(lambda: route(host)["follow"] and route(one)["follow"])
    ears(one, "Wired")
    set_sound(host, on=False)
    ears(one, "Wired")  # nothing has moved
    assert goes(host) is None
    ears(one)
    assert goes(host) is None
    ears(one, "Wired")
    set_sound(host, to=ident(two))
    ears(one)
    assert goes(host) == ("Host", "Two")  # chosen by hand, and not for these earphones
    for _ in range(5):  # nothing piles up
        ears(one, "Wired")
        set_sound(host, on=False)
        ears(one)
    assert not route(host)["without"]
    # Turned off, it stays as it is.
    ears(one, "Wired")
    set_sound(host, follow=False)
    ears(one)
    assert goes(host) == ("Host", "One")


def test_following_begins_with_earphones_already_in(three, ears):
    host, one, two = three
    ears(one, "Wired", "Buds")
    set_sound(host, follow=True)
    assert goes(host) == ("Host", "One")
    ears(one, "Buds")
    assert goes(host) == ("Host", "One")  # one pair is still there
    ears(one)
    assert goes(host) is None
    set_sound(host, on=True, follow=False)
    ears(one, "Wired")
    set_sound(host, follow=True)
    ears(one)
    assert goes(host) is None  # it was heard there because of the earphones
    ears(one, "Wired")
    ears(host, "Headset")
    set_sound(host, follow=False, on=False)
    set_sound(host, follow=True)
    assert goes(host) is None  # which ones are meant is not clear
    ears(host)
    ears(host, "Headset")
    assert goes(host) == ("One", "Host")


def test_scenes_and_earphones_together(three, ears):
    host, one, _ = three
    use = lambda id: host.do("use_scene", {"id": id})
    set_sound(host, follow=True)
    # Earphones first: the scene wins until they move.
    ears(one, "Wired")
    use("movie")  # what the first other computer plays, here
    assert goes(host) == ("One", "Host")
    use(None)
    assert goes(host) == ("Host", "One")
    ears(one)
    assert goes(host) is None
    # Taken out, or put in, while a scene is on.
    ears(one, "Wired")
    use("movie")
    ears(one)
    use(None)
    assert goes(host) is None
    use("movie")
    ears(one, "Wired")
    assert goes(host) == ("Host", "One")
    use(None)
    assert goes(host) == ("Host", "One")
    ears(one)
    assert goes(host) is None
    use("movie")
    ears(one, "Wired")
    ears(one)
    assert goes(host) == ("One", "Host")


def test_earphones_moved_while_rybbon_was_closed(three, ears):
    host, one, _ = three
    set_sound(host, follow=True)
    ears(one, "Wired")
    kept = Config(host.config.dir)
    assert kept["earphones"][ident(one)] == ["Wired"] and kept["sound"]["to"] == ident(one)
    one.do("set_role", {"role": "host"})  # goes away
    wait(lambda: route(host)["status"] == "waiting")
    assert goes(host) == ("Host", "One")  # and plays here for now
    one.do("set_role", {"role": "guest"})
    wait(lambda: ident(one) in host.role.links)
    ears(one)
    assert goes(host) is None


def test_earphones_in_a_computer_that_has_been_forgotten(three, ears):
    host, one, two = three
    set_sound(host, follow=True)
    ears(one, "Wired")
    host.do("forget_device", {"id": ident(one)})
    assert goes(host) is None and not route(host)["without"]
    ears(two, "Buds")
    assert goes(host) == ("Host", "Two") and ident(one) not in host.config["earphones"]


def test_earphones_the_system_takes_for_speakers(three, ears):
    host, one, two = three
    own = lambda e, name: set_sound(two, own={"id": ident(e), "name": name})  # from any computer
    wait(lambda: two.do("state", {})["sound"])
    set_sound(host, follow=True)
    assert goes(host) is None
    own(one, "Speakers")
    wait(lambda: goes(host) == ("Host", "One"))
    assert host.config["own_earphones"] == {ident(one): "Speakers"}
    ears(two, "Buds")  # found by itself, as before
    assert goes(host) == ("Host", "Two")
    ears(two)
    assert goes(host) == ("Host", "One")
    outputs = {"leaks": False, "others": ["Screen"], "earphones": []}  # taken out: their device goes away
    tell = lambda: one.role.sessions[ident(host)].send("microphones", names=[], outputs=outputs)
    one.loop.call_soon_threadsafe(tell)
    wait(lambda: goes(host) is None)
    outputs["others"].append("Speakers")
    one.loop.call_soon_threadsafe(tell)
    wait(lambda: goes(host) == ("Host", "One"))
    set_sound(host, own={})
    assert goes(host) is None and not host.config["own_earphones"] and not route(host)["without"]
    with pytest.raises(protocol.ProtocolError):
        host.role.sound.set_route("sound", {"own": {"id": "nobody", "name": "Speakers"}})


def test_earphones_by_name(monkeypatch):
    names = ["Speakers (Realtek(R) Audio)", "Speakers (HyperX Cloud Headset)", "Headphones (2- USB)", "Galaxy Buds2 Pro",
             "Earphone", "AirPods Pro", "Speakers (AB13X USB Audio)", "Screen", "Rear speakers", "Gear 4"]
    monkeypatch.setattr(audio, "_library", lambda: None)
    monkeypatch.setattr(audio, "_listed", lambda _: ([(name, name.encode(), False) for name in names], []))
    monkeypatch.setattr(audio, "earphones", set)
    assert audio.outputs()["earphones"] == sorted(names[1:7])


def test_earphones_are_noticed_soon(monkeypatch):
    """Without looking through all devices, and only while something waits for it."""
    worn, looks, told = set(), [], []
    monkeypatch.setattr(audio, "devices", lambda: looks.append(1) or ([], {"earphones": sorted(worn)}))
    monkeypatch.setattr(audio, "earphones", lambda: set(worn))
    monkeypatch.setattr(sound, "GLANCE", 0.02)
    power, following = type("Power", (), {"low": False}), []

    async def go():
        task = asyncio.create_task(sound.watch_devices(lambda _, outputs: told.append(outputs["earphones"]), power, lambda: following))
        await asyncio.sleep(0.2)
        assert told == [[]] and len(looks) == 1
        task.cancel()
        following.append(True)
        task = asyncio.create_task(sound.watch_devices(lambda _, outputs: told.append(outputs["earphones"]), power, lambda: following))
        await asyncio.sleep(0.2)
        assert len(looks) == 2
        worn.add("Wired")
        await asyncio.sleep(0.2)
        assert told[-1] == ["Wired"] and len(looks) == 3
        task.cancel()
    asyncio.run(go())


def test_controlled_from_the_guest(three, devices):
    host, one, two = three
    wait(lambda: one.do("state", {})["sound"])
    one.do("set_sound", {"name": "sound", "changes": {"on": True, "volume": 0.5}})
    _, player = check_flow(devices, "system")
    wait(lambda: route(one)["status"] == "live")
    one.do("set_sound", {"name": "sound", "changes": {"volume": 0.25}})
    wait(lambda: player.volume == 0.25)
    assert not player.closed
    wait(lambda: route(two)["volume"] == 0.25)


def test_choosing_the_other_end_trades_places(three, devices):
    host, one, _ = three
    before = route(host)
    host.do("set_sound", {"name": "sound", "changes": {"from": before["to"]}})
    assert (route(host)["from"], route(host)["to"]) == (before["to"], before["from"])
    with pytest.raises(UserError):
        host.do("set_sound", {"name": "sound", "changes": {"from": "nobody"}})


def test_problems_are_shown_and_tried_again(three, devices, monkeypatch):
    host, one, _ = three
    monkeypatch.setattr("sidestep.sound.RETRY", 0.2)
    devices.Player.problem = SoundError("no cable", "driver")
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})  # fails on the guest
    host.do("set_sound", {"name": "mic", "changes": {"on": True}})  # fails here
    for name in ("sound", "mic"):
        wait(lambda: (route(host, name)["status"], route(host, name)["detail"]) == ("driver", "no cable"))
    devices.Player.problem = None
    for name in ("sound", "mic"):
        wait(lambda: route(host, name)["status"] == "live")


def test_what_a_shared_microphone_needs_can_be_installed(three, monkeypatch):
    host, _, _ = three
    there, answers = [False], [False, True, True]
    assert host.do("state", {})["cable_setup"] is None  # nothing comes along on this system
    with pytest.raises(UserError):
        host.do("install_cable", {})
    monkeypatch.setattr(audio, "has_cable", lambda: there[0])
    monkeypatch.setattr(host.backend, "install_cable", lambda: answers.pop(0), raising=False)
    status = lambda: host.do("state", {})["cable_setup"]
    host.cable_setup = "ready"
    host.do("install_cable", {})  # the person said no
    wait(lambda: len(answers) == 2 and status() == "ready")
    there[0] = True
    host.do("install_cable", {})
    wait(lambda: len(answers) == 1 and status() == "ready")
    there[0] = False
    host.do("install_cable", {})
    wait(lambda: status() == "restart")
    with pytest.raises(UserError):
        host.do("install_cable", {})


def test_installing_the_cable_keeps_the_sound_where_it_was(monkeypatch):
    from sidestep.backends import wincable
    main, there, runs = ["Speakers"], [False], []

    def setup(command, **_):
        runs.append(command)
        there[0], main[0] = True, "CABLE Input"  # as Windows does with a new device

    monkeypatch.setattr(wincable.subprocess, "run", setup)
    monkeypatch.setattr(wincable.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(audio, "has_cable", lambda: there[0])
    monkeypatch.setattr(audio, "main_output", lambda: main[0])
    monkeypatch.setattr(audio, "play_through", lambda name: main.__setitem__(0, name))
    wincable.install()
    wincable.install()  # there already
    assert main == ["Speakers"] and len(runs) == 1


def test_devices_close_when_a_computer_leaves_and_reopen(three, devices, monkeypatch):
    host, one, _ = three
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})
    capture, player = check_flow(devices, "system")
    one.do("set_role", {"role": "host"})  # goes away
    wait(lambda: capture.closed and player.closed)
    assert route(host)["status"] == "waiting"
    one.do("set_role", {"role": "guest"})
    check_flow(devices, "system")


def test_a_lost_device_is_replaced(three, devices, monkeypatch):
    host, _, _ = three
    monkeypatch.setattr("sidestep.sound.RETRY", 0.2)
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})
    capture, player = check_flow(devices, "system")
    player.on_stop()
    wait(lambda: capture.closed and player.closed)
    check_flow(devices, "system")


# The buffer

def tone(ms, start=0):
    return array.array("h", (int(9000 * math.sin((start + i) * 0.03)) for i in range(ms * 48) for _ in "LR")).tobytes()


def play(arrivals, seconds, ppm=0):
    """Simulate playback. arrivals(ms) says how many milliseconds arrive then."""
    buffer, out, sent, owed = Buffer(), [], 0, 0.0
    clock = [0.0]
    real, time.monotonic = time.monotonic, lambda: clock[0]
    try:
        for ms in range(0, seconds * 1000, 10):
            clock[0] = ms / 1000
            owed += arrivals(ms) * 48 * (1 + ppm / 1e6)
            n = int(owed)
            if n:
                buffer.push(array.array("h", (int(9000 * math.sin((sent + i) * 0.03)) for i in range(n) for _ in "LR")).tobytes())
                sent, owed = sent + n, owed - n
            out.append(buffer.pull(10 * MS))
    finally:
        time.monotonic = real
    return buffer, out


def loudest_step(blocks):
    a = array.array("h", b"".join(blocks))
    return max(abs(a[i + 2] - a[i]) for i in range(0, len(a) - 2, 2))


def test_steady_sound_has_little_delay():
    buffer, out = play(lambda ms: 10, 10)
    assert buffer.waiting < 40
    assert loudest_step(out[10:]) < 400  # an unbroken tone; no clicks


@pytest.mark.parametrize("ppm", [-300, -100, 100, 300])
def test_clocks_that_differ(ppm):
    buffer, out = play(lambda ms: 10, 120, ppm)
    assert buffer.waiting < 45
    assert loudest_step(out[10:]) < 700
    assert not any(block == bytes(10 * MS) for block in out[10:])


def test_delay_shrinks_after_the_network_stalls():
    # Nothing for 400 ms, then all of it at once.
    buffer, _ = play(lambda ms: 0 if 2000 <= ms < 2400 else 410 if ms == 2400 else 10, 20)
    assert buffer.waiting < 60


def test_quiet_then_sound_again():
    buffer, out = play(lambda ms: 10 if ms < 1000 or ms >= 2000 else 0, 3)
    assert out[150] == bytes(10 * MS)
    assert out[-1] != bytes(10 * MS)
    assert buffer._reserve == Buffer.LEAST  # silence is not a network problem


def test_real_library_loads():
    import miniaudio
    device = miniaudio.PlaybackDevice(
        miniaudio.SampleFormat.SIGNED16, 2, audio.RATE, 10, backends=[miniaudio.Backend.NULL])
    device.close()
