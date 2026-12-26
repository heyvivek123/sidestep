"""Two real Rybbon engines on two virtual X11 screens.

xdotool plays the user's hand on the host's screen; the guest's screen is
inspected directly. Needs Xvfb, xdotool, xclip and xterm.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

from sidestep import handover, protocol, transfers
from sidestep.config import Config
from sidestep.engine import Engine, Link, UserError
from sidestep.looks import LOOKS
from sidestep.screens import ScreenError

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not all(map(shutil.which, ("Xvfb", "xdotool", "xclip", "xterm"))),
    reason="needs Xvfb, xdotool, xclip and xterm")

SIDE = int(os.environ.get("TEST_SIDE", 0))  # another number for each part, to run them at the same time
HOST, GUEST, PORT = f":{91 + 2 * SIDE}", f":{92 + 2 * SIDE}", 24950 + 1000 * SIDE
CLIPBOARD = threading.Lock()


def wait(check, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("timed out waiting for " + getattr(check, "__name__", "condition"))


def tool(screen, *args):
    return subprocess.run(["xdotool", *map(str, args)], env={**os.environ, "DISPLAY": screen},
                          capture_output=True, text=True, check=True).stdout


def cursor(screen):
    out = dict(p.split("=") for p in tool(screen, "getmouselocation", "--shell").split())
    return int(out["X"]), int(out["Y"])


@pytest.fixture(scope="module")
def screens():
    servers = [
        subprocess.Popen(["Xvfb", HOST, "-screen", "0", "1000x800x24"], stderr=subprocess.DEVNULL),
        subprocess.Popen(["Xvfb", GUEST, "-screen", "0", "1600x1200x24"], stderr=subprocess.DEVNULL),
    ]
    time.sleep(1)
    yield
    for s in servers:
        s.terminate()


def make_engine(directory, screen, monkeypatch, **settings):
    from sidestep.backends.x11 import X11Backend
    monkeypatch.setenv("DISPLAY", screen)
    config = Config(directory)
    config.data.update(settings)
    backend = X11Backend()

    # Both computers share this process, so give each its own clipboard display.
    def on_screen(function):
        def wrapped(*args):
            real = subprocess.run
            env = {**os.environ, "DISPLAY": screen}
            import sidestep.backends.x11 as module
            module.subprocess = type("S", (), {
                "run": staticmethod(lambda *a, **k: real(*a, env=env, **k)),
                "TimeoutExpired": subprocess.TimeoutExpired,
                "DEVNULL": subprocess.DEVNULL,
            })
            return function(*args)
        return wrapped

    for name in ("get_clipboard", "set_clipboard", "get_image", "set_image", "clipboard_is_secret"):
        inner = on_screen(getattr(backend, name))

        def locked(*args, _inner=inner):
            with CLIPBOARD:
                return _inner(*args)
        setattr(backend, name, locked)
    # The capture connection is opened later; pin it to the right screen.
    grab = backend.grab

    def grab_here(emit):
        os.environ["DISPLAY"] = screen
        return grab(emit)
    backend.grab = grab_here
    shortcuts = backend.watch_shortcuts

    def shortcuts_here(emit):
        os.environ["DISPLAY"] = screen
        return shortcuts(emit)
    backend.watch_shortcuts = shortcuts_here
    engine = Engine(config, backend)
    engine.start()
    return engine


@pytest.fixture
def pair(screens, tmp_path, monkeypatch):
    monkeypatch.setattr(protocol, "DISCOVERY_PORT", PORT + 1)
    tool(HOST, "mousemove", 500, 400)
    host = make_engine(tmp_path / "h", HOST, monkeypatch, role="host", port=PORT, name="Host")
    guest = make_engine(tmp_path / "g", GUEST, monkeypatch, role="guest", port=PORT, name="Guest")
    host.do("start_pairing", {})
    guest.do("pair", {"address": "127.0.0.1", "code": host.do("state", {})["code"]})
    wait(lambda: host.do("state", {})["devices"][0]["online"])
    yield host, guest
    guest.stop()
    host.stop()


def active(host):
    return host.do("state", {})["active"]


def cross(host):
    tool(HOST, "mousemove", 999, 400)
    wait(lambda: active(host))
    wait(lambda: abs(cursor(GUEST)[1] - 600) < 5 and cursor(GUEST)[0] < 10)


def push(dx, dy, steps=1):
    for _ in range(steps):
        tool(HOST, "mousemove_relative", "--", dx, dy)
        time.sleep(0.01)


def test_cross_move_and_return(pair):
    host, _ = pair
    cross(host)
    push(50, -20, 10)
    wait(lambda: abs(cursor(GUEST)[0] - 504) < 5 and abs(cursor(GUEST)[1] - 400) < 5)
    push(-100, 0, 7)
    wait(lambda: active(host) is None)
    x, y = wait(lambda: cursor(HOST))
    assert x > 980 and abs(y - 267) < 8  # 400/1200 of the way down, on an 800 pixel screen


def test_a_small_move_back_after_crossing_stays(pair):
    """A hand that has just pushed the cursor across often springs back a little."""
    host, _ = pair
    cross(host)
    push(-12, 0)
    time.sleep(.25)
    assert active(host)
    wait(lambda: not active(host), 2)  # but it goes back for someone who stays there
    push(12, 0)
    time.sleep(.25)
    assert not active(host)
    push(-200, 0)
    tool(HOST, "mousemove", 999, 400)
    wait(lambda: active(host), .4)  # and at once for a cursor that has been away from the edge
    push(200, 0)
    push(-300, 0)
    wait(lambda: not active(host), .4)


def test_a_slow_cursor_gets_from_one_screen_to_the_next():
    link = Link(None, "g", {}, {"w": 3390, "h": 1080, "x": 0, "y": 0, "screens": [[0, 0, 1470, 956], [1470, 0, 1920, 1080]]}, "0.21.0")
    x, y = 1460, 500
    for _ in range(100):
        x, y = link.inside(x + .25, y, link.part(x + .25, y) or link.nearest(x, y))
    assert x == 1485
    assert int(link.inside(9999, y)[0]) == 3389


def test_typing_reaches_the_guest(pair, tmp_path):
    host, _ = pair
    out = tmp_path / "typed"
    term = subprocess.Popen(["xterm", "-geometry", "80x20+0+400", "-e", f"head -n1 > {out}"],
                            env={**os.environ, "DISPLAY": GUEST})
    try:
        time.sleep(1)
        cross(host)
        push(50, 0, 2)
        tool(HOST, "type", "Hello, World 42!")
        tool(HOST, "key", "Return")
        wait(lambda: out.exists() and out.read_text().strip())
        assert out.read_text().strip() == "Hello, World 42!"
    finally:
        term.kill()


def test_clicks_and_scrolling_reach_the_guest(pair):
    from Xlib import X, display
    host, _ = pair
    d = display.Display(GUEST)
    window = d.screen().root.create_window(
        0, 0, 1600, 1200, 0, X.CopyFromParent, event_mask=X.ButtonPressMask | X.ButtonReleaseMask)
    window.map()
    d.sync()
    cross(host)
    for button in (1, 2, 3, 4, 5, 8):
        tool(HOST, "click", button)
    time.sleep(0.3)
    seen = [(e.type == X.ButtonPress, e.detail) for e in iter(
        lambda: d.next_event() if d.pending_events() else None, None)]
    d.close()
    assert seen == [(down, b) for b in (1, 2, 3, 4, 5, 8) for down in (True, False)]


def test_scroll_speed(pair):
    host, guest = pair
    cross(host)
    sent, link = [], host.role.active
    guest.backend.scroll = lambda dx, dy: sent.append((dx, dy))
    wait(lambda: guest.do("state", {})["desk"])

    def scroll(speed, *amounts, invert=False):
        sent.clear()
        for key, value in (("scroll_speed", speed), ("invert_scroll", invert)):
            guest.do("set_device", {"id": link.id, "key": key, "value": value})  # from either window
        for dy in amounts:
            host.loop.call_soon_threadsafe(host.role._on_input, "scroll", 0, dy)
        time.sleep(.2)
        return sum(dy for _, dy in sent)

    assert scroll(1, 120) == 120
    assert scroll(2.5, 120, -240) == -300
    assert scroll(2, 120, invert=True) == -240
    assert scroll(9, 120) == 600  # five times at most
    assert scroll(.25, *[3] * 40) == 30  # small movements add up
    assert all(type(v) is int for pair in sent for v in pair)


def test_escape_hotkey_returns_and_releases_keys(pair):
    host, guest = pair
    cross(host)
    tool(HOST, "keydown", "Control_L", "keydown", "Alt_L")
    wait(lambda: guest.role.keys == {"ControlLeft", "AltLeft"})
    tool(HOST, "key", "Escape")
    wait(lambda: active(host) is None)
    wait(lambda: not guest.role.keys)
    tool(HOST, "keyup", "Control_L", "keyup", "Alt_L")


def test_losing_the_guest_gives_input_back(pair):
    host, guest = pair
    cross(host)
    guest.do("set_role", {"role": "host"})
    wait(lambda: active(host) is None)
    before = cursor(HOST)
    push(-30, 0)
    assert cursor(HOST)[0] < before[0]


def test_reconnects_after_the_host_restarts(pair):
    host, _ = pair
    host.do("set_role", {"role": "host"})
    wait(lambda: host.do("state", {})["devices"][0]["online"], 10)


def test_no_crossing_while_dragging_or_locked(pair):
    host, _ = pair
    tool(HOST, "mousedown", 1)
    tool(HOST, "mousemove", 999, 400)
    time.sleep(0.4)
    assert active(host) is None
    # Leave the edge first: letting go while resting on it switches, as it should.
    tool(HOST, "mousemove", 500, 400)
    tool(HOST, "mouseup", 1)
    host.do("set_locked", {"locked": True})
    tool(HOST, "mousemove", 999, 400)
    time.sleep(0.4)
    assert active(host) is None


def test_no_crossing_while_the_cursor_is_unknown(pair, monkeypatch):
    """Windows does not tell where the cursor is while it is locked."""
    host, _ = pair
    id_ = host.do("state", {})["devices"][0]["id"]
    host.do("move_device", {"id": id_, "x": -1, "y": 0})
    monkeypatch.setattr(host.backend, "cursor", lambda: None)
    time.sleep(0.4)
    assert active(host) is None
    monkeypatch.undo()
    # Nor does a display that is just changing count as an edge.
    monkeypatch.setattr(host.backend, "screen", lambda: (0, 0, 0, 0))
    time.sleep(0.4)
    assert active(host) is None
    monkeypatch.undo()
    tool(HOST, "mousemove", 0, 400)
    wait(lambda: active(host))


def test_recovers_when_the_mouse_is_no_longer_captured(pair, monkeypatch):
    host, guest = pair
    cross(host)
    tool(HOST, "mousedown", 1)
    wait(lambda: guest.role.buttons)
    answers = [False]
    monkeypatch.setattr(host.backend, "still_grabbed", lambda: not answers or answers.pop())
    wait(lambda: not guest.role.buttons)  # nothing stays held
    tool(HOST, "mouseup", 1)
    assert active(host)
    push(50, 0, 4)
    wait(lambda: cursor(GUEST)[0] > 150)


def test_returns_when_the_mouse_cannot_be_captured(pair, monkeypatch):
    host, _ = pair
    cross(host)
    monkeypatch.setattr(host.backend, "still_grabbed", lambda: False)
    wait(lambda: active(host) is None)
    assert "administrator" in host.do("state", {})["error"]
    monkeypatch.undo()
    cross(host)  # and it can go over again
    assert not host.do("state", {})["error"]


def test_returns_when_the_screen_is_locked(pair, monkeypatch):
    host, _ = pair
    cross(host)
    monkeypatch.setattr(host.backend, "still_grabbed", lambda: False)
    monkeypatch.setattr(host.backend, "cursor", lambda: None)
    wait(lambda: active(host) is None)
    assert not host.do("state", {})["error"]


def test_a_lock_screen_that_shows_the_cursor_keeps_mouse_and_keyboard(pair, monkeypatch):
    """As on a Mac, where the person may be typing a password."""
    host, _ = pair
    cross(host)
    monkeypatch.setattr(host.backend, "still_grabbed", lambda: False)
    monkeypatch.setattr(host.backend, "locked", lambda: True)
    wait(lambda: active(host) is None)
    assert not host.do("state", {})["error"]
    tool(HOST, "mousemove", 999, 400)
    time.sleep(.3)
    assert active(host) is None
    monkeypatch.undo()
    wait(lambda: active(host))


def test_options_apply(pair):
    host, guest = pair
    id_ = host.do("state", {})["devices"][0]["id"]
    host.do("set_device", {"id": id_, "key": "speed", "value": 2})
    host.do("set_device", {"id": id_, "key": "swap_ctrl_meta", "value": True})
    host.do("move_device", {"id": id_, "x": 0, "y": -1})
    tool(HOST, "mousemove", 500, 0)
    wait(lambda: active(host))
    wait(lambda: cursor(GUEST)[1] > 1190)
    start = cursor(GUEST)
    push(50, 0)
    wait(lambda: abs(cursor(GUEST)[0] - start[0] - 100) < 3)
    tool(HOST, "keydown", "Control_L")
    wait(lambda: guest.role.keys == {"MetaLeft"})
    tool(HOST, "keyup", "Control_L")


def test_clipboard_goes_both_ways(pair):
    def copy(screen, text):
        subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode(),
                       env={**os.environ, "DISPLAY": screen}, stdout=subprocess.DEVNULL)

    def paste(screen):
        return subprocess.run(["xclip", "-selection", "clipboard", "-o"], capture_output=True,
                              env={**os.environ, "DISPLAY": screen}).stdout.decode()

    time.sleep(1)
    copy(HOST, "from host: héllo ✓")
    wait(lambda: paste(GUEST) == "from host: héllo ✓")
    copy(GUEST, "from guest\nline 2")
    wait(lambda: paste(HOST) == "from guest\nline 2")


def test_wrong_code_is_refused_and_attempts_run_out(pair):
    host, guest = pair
    host.do("start_pairing", {})
    code = host.do("state", {})["code"]
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    for _ in range(5):
        with pytest.raises(UserError, match="not right"):
            guest.do("pair", {"address": "127.0.0.1", "code": wrong})
    with pytest.raises(UserError):  # even the right code is dead now
        guest.do("pair", {"address": "127.0.0.1", "code": code})


def test_both_computers_agree_on_the_hosts_gradient(pair):
    host, guest = pair
    mine, theirs = host.do("state", {}), guest.do("state", {})["hosts"][0]
    assert mine["look"] == theirs["look"]
    assert mine["devices"][0]["look"] != mine["look"]


def test_forgotten_guest_cannot_come_back(pair):
    host, guest = pair
    id_ = host.do("state", {})["devices"][0]["id"]
    host.do("forget_device", {"id": id_})
    wait(lambda: "removed" in (guest.do("state", {})["hosts"][0]["status"] or ""), 10)
    assert not host.do("state", {})["devices"]


def test_guest_refuses_an_impostor(pair):
    host, guest = pair
    id_ = next(iter(guest.config["hosts"]))
    guest.config["hosts"][id_]["fingerprint"] = "0" * 64
    host.do("set_role", {"role": "host"})
    wait(lambda: "Another computer" in (guest.do("state", {})["hosts"][0]["status"] or ""), 10)
    assert not host.do("state", {})["devices"][0]["online"]


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    folder = tmp_path / "downloads"
    folder.mkdir()
    monkeypatch.setattr(transfers, "downloads_folder", lambda: folder)
    return folder


def peer(engine, group):
    return engine.do("state", {})[group][0]["id"]


def test_files_go_both_ways(pair, downloads):
    host, guest = pair
    big = os.urandom(20_000_000)
    host.send_file(peer(host, "devices"), "photo.bin", len(big), io.BytesIO(big).read)
    assert (downloads / "photo.bin").read_bytes() == big
    guest.send_file(peer(guest, "hosts"), "photo.bin", 5, io.BytesIO(b"small").read)
    assert (downloads / "photo (2).bin").read_bytes() == b"small"
    guest.send_file(peer(guest, "hosts"), "empty.txt", 0, io.BytesIO(b"").read)
    assert (downloads / "empty.txt").read_bytes() == b""
    assert len(list(downloads.iterdir())) == 3  # no leftovers
    assert {t["status"] for e in pair for t in e.do("state", {})["transfers"]} == {"done"}


def test_mouse_stays_responsive_during_a_transfer(pair, downloads):
    host, _ = pair
    size = 400_000_000
    sender = threading.Thread(target=lambda: host.send_file(
        peer(host, "devices"), "huge", size, lambda n: bytes(n)))
    sender.start()
    wait(lambda: any(t["status"] == "active" and t["moved"] for t in host.do("state", {})["transfers"]))
    cross(host)
    push(50, 0, 4)
    wait(lambda: abs(cursor(GUEST)[0] - 204) < 5, 1)
    assert sender.is_alive()
    sender.join(60)
    assert (downloads / "huge").stat().st_size == size


@pytest.mark.parametrize("from_host", [True, False])
@pytest.mark.parametrize("by_sender", [True, False])
def test_a_file_can_be_paused_and_continued_or_stopped(pair, downloads, monkeypatch, from_host, by_sender):
    monkeypatch.setattr(transfers, "SIGN_OF_LIFE", .2)
    monkeypatch.setattr(transfers, "STALLED_AFTER", 1)
    sender, receiver = pair if from_host else pair[::-1]
    chooser = sender if by_sender else receiver
    data = os.urandom(30_000_000)
    target = peer(sender, "devices" if from_host else "hosts")
    latest = lambda engine: engine.do("state", {})["transfers"][0]

    def start():
        stream, problems = io.BytesIO(data), []

        def read(n):  # slow enough to be caught
            time.sleep(.02)
            return stream.read(n)

        def send():
            try:
                sender.send_file(target, "long.bin", len(data), read)
            except UserError as e:
                problems.append(str(e))
        thread = threading.Thread(target=send)
        thread.start()
        wait(lambda: all(e.do("state", {})["transfers"] and latest(e)["status"] == "active" and latest(e)["moved"] for e in pair))
        return thread, problems

    thread, problems = start()
    chooser.do("pause_transfer", {"id": latest(chooser)["id"], "on": True})
    wait(lambda: all(latest(e)["paused"] for e in pair))
    time.sleep(.5)
    before = latest(sender)["moved"]
    time.sleep(1.5)  # longer than one that says nothing may take
    assert latest(sender)["status"] == latest(receiver)["status"] == "active"
    assert latest(sender)["moved"] - before < 20 and before < len(data)
    other = receiver if by_sender else sender
    other.do("pause_transfer", {"id": latest(other)["id"], "on": False})
    thread.join(20)
    assert not problems and (downloads / "long.bin").read_bytes() == data

    (downloads / "long.bin").unlink()
    for paused in (False, True):
        thread, problems = start()
        if paused:
            chooser.do("pause_transfer", {"id": latest(chooser)["id"], "on": True})
        chooser.do("stop_transfer", {"id": latest(chooser)["id"]})
        thread.join(5)
        assert not thread.is_alive() and len(problems) == 1 and problems[0].startswith("Stopped")
        wait(lambda: not list(downloads.iterdir()))
        wait(lambda: {latest(e)["status"] for e in pair} == {"stopped"})
        assert latest(chooser)["error"] == "Stopped." and " on " in latest(other)["error"]
    with pytest.raises(UserError):
        chooser.do("stop_transfer", {"id": latest(chooser)["id"]})
    sender.send_file(target, "next.txt", 2, io.BytesIO(b"ok").read)  # and the next one goes through
    assert (downloads / "next.txt").read_bytes() == b"ok"


def test_interrupted_file_leaves_nothing_behind(pair, downloads):
    host, _ = pair
    with pytest.raises(UserError):
        host.send_file(peer(host, "devices"), "cut.bin", 1_000_000, io.BytesIO(b"x" * 1000).read)
    wait(lambda: not list(downloads.iterdir()))


@pytest.mark.parametrize("given, saved", [
    ("../../.bashrc", "bashrc"), ("C:\\Windows\\evil.dll", "evil.dll"), ("a:b?.txt", "a_b_.txt"),
    ("CON.txt", "_CON.txt"), ("..", "file"), ("", "file"), ("x" * 400 + ".pdf", "x" * 180 + ".pdf"),
])
def test_file_names_are_made_safe(given, saved):
    assert transfers.safe_name(given) == saved


def test_images_go_both_ways(pair):
    def copy(screen, png):
        subprocess.run(["xclip", "-selection", "clipboard", "-t", "image/png"], input=png,
                       env={**os.environ, "DISPLAY": screen}, stdout=subprocess.DEVNULL)

    def paste(screen):
        time.sleep(0.5)  # xclip can stall when two programs read an image at once
        try:
            return subprocess.run(["xclip", "-selection", "clipboard", "-o", "-t", "image/png"],
                                  capture_output=True, env={**os.environ, "DISPLAY": screen}, timeout=2).stdout
        except subprocess.TimeoutExpired:
            return b""

    time.sleep(1)
    first, second = (b"\x89PNG" + os.urandom(n) for n in (3_000_000, 2_000))
    copy(HOST, first)
    wait(lambda: paste(GUEST) == first)
    copy(GUEST, second)
    wait(lambda: paste(HOST) == second)


def send_folder(engine, group, folder):
    reader = transfers.FolderReader(folder)
    engine.send_file(peer(engine, group), reader.name, reader.size, reader.read, reader.files)


def contents(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


def test_folders_go_both_ways(pair, downloads, tmp_path):
    host, guest = pair
    folder = tmp_path / "Holiday clips"
    (folder / "day 1" / "raw").mkdir(parents=True)
    (folder / "empty").mkdir()
    (folder / "day 1" / "a.bin").write_bytes(os.urandom(700_000))
    (folder / "day 1" / "raw" / "nothing.txt").touch()
    (folder / "z.txt").write_bytes(b"last")
    for i in range(200):
        (folder / "day 1" / f"{i}.txt").write_text(str(i))
    send_folder(host, "devices", folder)
    send_folder(guest, "hosts", folder)
    assert contents(downloads / "Holiday clips") == contents(folder) == contents(downloads / "Holiday clips (2)")
    assert len(list(downloads.iterdir())) == 2
    sent = host.do("state", {})["transfers"][-1]
    assert (sent["name"], sent["files"], sent["status"]) == ("Holiday clips", 203, "done")


def test_folder_cannot_write_outside_downloads(pair, downloads):
    host, _ = pair
    files = [["../../up.txt", 1], ["/etc/root.txt", 1], ["a\\..\\b.txt", 1], ["same", 1], ["same", 1]]
    host.send_file(peer(host, "devices"), "..", 5, io.BytesIO(b"12345").read, files)
    saved = contents(downloads)
    assert sorted(v for v in saved.values() if v) == [b"1", b"2", b"3", b"4", b"5"]
    assert not any((downloads.parent / name).exists() for name in ("up.txt", "root.txt"))


def test_interrupted_folder_leaves_nothing_behind(pair, downloads):
    host, _ = pair
    chunks = iter([b"x" * 1000, b""])
    with pytest.raises(UserError):
        host.send_file(peer(host, "devices"), "half", 2000, lambda n: next(chunks), [["a", 1000], ["b/c", 1000]])
    wait(lambda: not list(downloads.iterdir()))


def test_folder_list_must_add_up(pair, downloads):
    host, _ = pair
    for files in ([["a", 1]], [["a", -1], ["b", 3]], [["a"]], "a", [["a", True], ["b", 1]]):
        with pytest.raises(protocol.ProtocolError):
            host.send_file(peer(host, "devices"), "bad", 2, io.BytesIO(b"ab").read, files)


def test_copied_things_are_listed_and_can_be_copied_again(pair):
    host, guest = pair
    time.sleep(1)  # what was there at the start is not taken
    for screen, text in ((HOST, "first"), (GUEST, "second")):
        subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode(),
                       env={**os.environ, "DISPLAY": screen}, check=True)
        for engine in pair:
            wait(lambda: (engine.do("state", {})["copied"] or [{}])[0].get("text") == text)
    listed = host.do("state", {})["copied"]
    assert [c["text"] for c in listed] == ["second", "first"]
    assert [c["from"] for c in listed] == [guest.config["id"], host.config["id"]]
    host.do("copy_again", {"id": listed[1]["id"]})
    wait(lambda: guest.backend.get_clipboard() == "first")
    assert host.backend.get_clipboard() == "first"
    assert [c["text"] for c in host.do("state", {})["copied"]] == ["first", "second"]
    host.do("set_setting", {"key": "clipboard", "value": False})
    assert host.do("state", {})["copied"] == []


def test_shortcuts(pair):
    host, _ = pair
    tool(HOST, "key", "ctrl+alt+2")
    wait(lambda: active(host))
    tool(HOST, "key", "ctrl+alt+1")
    wait(lambda: not active(host))
    tool(HOST, "key", "ctrl+alt+3")  # no such computer
    tool(HOST, "key", "ctrl+alt+0")
    wait(lambda: host.do("state", {})["locked"])
    assert not active(host)
    tool(HOST, "key", "ctrl+alt+0")
    wait(lambda: not host.do("state", {})["locked"])


def test_corners_and_full_screen_apps_can_keep_the_cursor(pair, monkeypatch):
    host, _ = pair
    host.do("set_setting", {"key": "ignore_corners", "value": True})
    tool(HOST, "mousemove", 999, 20)
    time.sleep(0.4)
    assert not active(host)
    full = [True]
    monkeypatch.setattr(host.backend, "full_screen", lambda: full[0])
    host.do("set_setting", {"key": "stay_full_screen", "value": True})
    tool(HOST, "mousemove", 999, 400)
    time.sleep(0.4)
    assert not active(host)
    full[0] = False
    wait(lambda: active(host))


def test_computers_stay_awake_and_lock_together(pair, monkeypatch):
    host, guest = pair
    awake, locked, asked = {}, [False], []
    for engine in pair:
        monkeypatch.setattr(engine.backend, "keep_awake", lambda on, engine=engine: awake.update({engine: on}))
    monkeypatch.setattr(host.backend, "locked", lambda: locked[0])
    monkeypatch.setattr(guest.backend, "lock", lambda: asked.append(1))
    host.do("set_setting", {"key": "keep_awake", "value": True})
    wait(lambda: awake == {host: True, guest: True})
    host.do("set_setting", {"key": "lock_together", "value": True})
    time.sleep(1.2)
    assert not asked
    locked[0] = True
    wait(lambda: asked == [1])
    time.sleep(1.2)
    assert asked == [1]
    host.do("forget_device", {"id": guest.config["id"]})
    wait(lambda: awake == {host: False, guest: False})


def test_an_update_reaches_every_computer(pair, monkeypatch):
    begun = []
    for engine in pair:
        async def install(engine=engine):
            begun.append(engine)
        monkeypatch.setattr(engine.updates, "install", install)
    pair[1].do("update", {})
    wait(lambda: set(begun) == set(pair))
    assert pair[0].do("state", {})["devices"][0]["version"] == pair[0].do("state", {})["update"]["version"]
    assert pair[1].do("state", {})["hosts"][0]["version"]


def test_both_windows_show_and_change_the_same_desk(pair):
    host, guest = pair
    me = guest.config["id"]

    def desk():
        return guest.do("state", {})["desk"]

    wait(desk)
    for command, args, check in (
        ("move_device", {"id": me, "x": 0, "y": -1}, lambda d: (d["x"], d["y"]) == (0, -1)),
        ("set_device", {"id": me, "key": "speed", "value": 1.5}, lambda d: d["speed"] == 1.5),
        ("set_look", {"id": me, "look": "coral"}, lambda d: d["look"] == "coral"),
    ):
        guest.do(command, args)
        # The answer comes after the news, so neither window ever jumps back.
        assert check(desk()["devices"][0]) and check(host.do("state", {})["devices"][0])
    for key, value in (("edge_delay_ms", 200), ("ignore_corners", True), ("keep_awake", True)):
        guest.do("set_setting", {"key": key, "value": value})
        assert host.config[key] == desk()[key] == value
    guest.do("switch", {"id": me})
    assert active(host) and desk()["active"] == me
    guest.do("switch", {"id": None})
    assert not active(host) and desk()["active"] is None
    guest.do("set_locked", {"locked": True})
    assert host.do("state", {})["locked"] and desk()["locked"]
    host.do("set_locked", {"locked": False})
    wait(lambda: not desk()["locked"])
    guest.do("set_name", {"name": "Renamed"})
    host.do("set_name", {"name": "Tower"})
    wait(lambda: host.do("state", {})["devices"][0]["name"] == "Renamed" == desk()["devices"][0]["name"])
    wait(lambda: desk()["name"] == guest.do("state", {})["hosts"][0]["name"] == "Tower")


def test_a_computer_can_only_ask_for_what_its_window_offers(pair):
    host, guest = pair
    wait(lambda: guest.do("state", {})["desk"])

    def ask(command, **args):
        import asyncio
        asyncio.run_coroutine_threadsafe(guest.role.ask(command, args), guest.loop).result(5)

    name = host.config["name"]
    for command, args in (("set_name", {"name": "x"}), ("set_role", {"role": "guest"}), ("clear_copied", {}),
                          ("set_setting", {"key": "autostart", "value": True}), ("update", {}),
                          ("set_setting", {"key": "clipboard", "value": False}), ("move_device", {"id": "nobody", "x": 1, "y": 1}),
                          ("set_device", {"id": guest.config["id"], "key": "token", "value": "x"}), ("switch", {"wrong": 1}),
                          ("move_device", {"id": guest.config["id"], "x": 0, "y": 0})):
        with pytest.raises(UserError):
            ask(command, **args)
    assert host.config["name"] == name and host.config["clipboard"] and host.config["role"] == "host"
    assert "token" not in str(guest.do("state", {})["desk"])


def test_adding_a_computer_from_the_other_window(pair):
    host, guest = pair
    wait(lambda: guest.do("state", {})["desk"])
    guest.do("start_pairing", {})
    code = guest.do("state", {})["desk"]["code"]
    assert len(code) == 6 and host.role.code["value"] == code
    assert host.do("state", {})["code"] is None  # only the window that asked shows it
    guest.do("cancel_pairing", {})
    assert guest.do("state", {})["desk"]["code"] is None and host.role.code is None


def test_the_desk_stays_when_the_main_computer_is_off(pair):
    host, guest = pair
    wait(lambda: guest.do("state", {})["desk"])
    guest.do("move_device", {"id": guest.config["id"], "x": -1, "y": 0})
    host.do("set_role", {"role": "guest"})
    wait(lambda: not guest.do("state", {})["desk"]["online"])
    desk = guest.do("state", {})["desk"]
    assert (desk["name"], desk["devices"][0]["x"], desk["devices"][0]["online"]) == ("Host", -1, False)
    with pytest.raises(UserError, match="Host is not connected"):
        guest.do("move_device", {"id": guest.config["id"], "x": 1, "y": 0})
    host.do("set_role", {"role": "host"})
    wait(lambda: guest.do("state", {})["desk"]["online"], 10)


def test_the_battery_of_each_computer_is_known_on_both(pair):
    host, guest = pair
    host.battery, guest.battery = {"percent": 50, "charging": True}, {"percent": 82, "charging": False}
    connection = next(iter(guest.role.sessions.values()))
    wait(lambda: host.do("state", {})["devices"][0]["battery"] == guest.battery)
    wait(lambda: (guest.do("state", {})["desk"] or {}).get("battery") == host.battery)
    for bad in ("full", {"percent": "9"}, {"percent": 900, "charging": 1}):
        guest.loop.call_soon_threadsafe(lambda c=connection, b=bad: c.send("battery", battery=b))
    wait(lambda: host.do("state", {})["devices"][0]["battery"] == {"percent": 100, "charging": True})


def test_the_icon_brings_the_cursor_back_from_either_computer(pair):
    host, guest = pair
    wait(lambda: guest.do("state", {})["desk"])
    for engine in pair:
        host.do("switch", {"id": guest.config["id"]})
        assert active(host)
        engine.bring_back()
        wait(lambda: not active(host))


def test_both_screens_light_up_where_the_cursor_crosses(pair, monkeypatch):
    from sidestep import light
    host, guest = pair
    lit = []
    monkeypatch.setattr(light, "show", lambda backend, edge, point, look, arriving, tell: lit.append(
        ("host" if backend is host.backend else "guest", edge, tuple(map(round, point)), look, arriving)))
    pc, mac = host.config["look"], host.config["devices"][guest.config["id"]]["look"]
    cross(host)
    wait(lambda: len(lit) == 2)
    assert sorted(lit) == [("guest", "left", (4, 600), mac, True), ("host", "right", (999, 400), mac, False)]
    lit.clear()
    push(-100, 0, 2)
    wait(lambda: len(lit) == 2)
    left, came = sorted(lit)
    assert left[:2] == ("guest", "left") and left[3:] == (pc, False)
    assert came[:2] == ("host", "right") and came[3:] == (pc, True) and came[2][0] > 980
    lit.clear()
    host.do("set_setting", {"key": "edge_light", "value": False})
    cross(host)
    host.do("switch", {"id": None})
    time.sleep(.3)
    assert not lit


def test_low_power_mode_is_up_to_each_computer(pair, monkeypatch):
    from sidestep import light
    host, guest = pair
    lit = []
    monkeypatch.setattr(light, "show", lambda backend, *_: lit.append("host" if backend is host.backend else "guest"))
    guest.do("set_power", {"changes": {"on": True}})
    assert guest.do("state", {})["power"]["low"] and not host.do("state", {})["power"]["low"]
    cross(host)
    wait(lambda: lit)
    push(60, 40, 2)  # the cursor still moves there
    host.do("switch", {"id": None})
    time.sleep(.3)
    assert set(lit) == {"host"}
    with pytest.raises(UserError, match="two different times"):
        guest.do("set_power", {"changes": {"from": "07:00"}})
    guest.do("set_power", {"changes": {"on": False, "battery": True, "below": 50}})
    guest.battery = {"percent": 50, "charging": False}
    assert guest.do("state", {})["power"]["why"] == "battery"


def test_an_update_by_itself_waits_for_both_computers(pair, monkeypatch):
    host, guest = pair
    began = []
    for engine in pair:
        monkeypatch.setattr(engine, "updating", lambda e=engine: began.append(e))
        engine._commanded = -1000
    wait(lambda: not host.in_use() and not guest.in_use())
    cross(host)
    assert host.in_use() and guest.in_use()
    host.loop.call_soon_threadsafe(host.update_all, True)
    wait(lambda: host in began)
    time.sleep(.2)
    assert guest not in began
    guest.do("set_setting", {"key": "auto_update", "value": False})
    host.do("switch", {"id": None})
    for engine in pair:
        engine._commanded = -1000
    wait(lambda: not guest.in_use())
    host.loop.call_soon_threadsafe(host.update_all, True)
    time.sleep(.3)
    assert guest not in began
    host.do("update", {})  # someone asked for it
    wait(lambda: guest in began)


def routes(host):
    sound = host.do("state", {})["sound"]
    return [(sound[name]["from"], sound[name]["to"]) if sound[name]["on"] else None for name in ("sound", "mic")]


def test_scenes_switch_sound_and_microphone_and_bring_them_back(pair):
    host, guest = pair
    pc, mac = host.config["id"], guest.config["id"]
    wait(lambda: guest.do("state", {})["desk"])
    state = lambda: host.do("state", {})
    assert [s["name"] for s in state()["scenes"]] == ["Call", "Work", "Movie night"] and state()["scene"] is None
    host.do("set_sound", {"name": "mic", "changes": {"on": True, "device": "Desk microphone", "from": pc}})
    before = routes(host)
    assert before == [None, (pc, mac)]
    guest.do("use_scene", {"id": "call"})  # from the other computer
    assert state()["scene"] == guest.do("state", {})["desk"]["scene"] == "call"
    assert routes(host) == [(pc, mac), (mac, pc)]
    host.do("set_sound", {"name": "sound", "changes": {"volume": .4}})
    host.do("use_scene", {"id": "movie"})
    assert state()["scene"] == "movie" and routes(host) == [(mac, pc), None]
    host.do("use_scene", {"id": None})
    assert state()["scene"] is None and routes(host) == before
    sound = state()["sound"]
    assert sound["mic"]["device"] == "Desk microphone" and sound["sound"]["volume"] == .4  # how loud it is stays


MADE = "own:ff5500ff@0,2c7f904d@50,4d90b8ff@100;ecf7ff@95;07303f@90;round;22;100;100;100;100"


def test_orbs_that_somebody_makes_are_on_all_computers(pair):
    host, guest = pair
    pc, mac = host.config["id"], guest.config["id"]
    wait(lambda: guest.do("state", {})["desk"])
    looks = lambda: {host.config["look"], guest.do("state", {})["look"], *(s["look"] for s in host.do("state", {})["scenes"])}
    guest.do("save_orb", {"id": "a", "name": "  Lava ", "look": MADE})  # from the other computer
    assert host.do("state", {})["orbs"] == guest.do("state", {})["desk"]["orbs"] == [{"id": "a", "name": "Lava", "look": MADE}]
    guest.do("set_look", {"id": None, "look": MADE})
    host.do("change_scene", {"id": "call", "changes": {"look": MADE}})
    wait(lambda: guest.do("state", {})["look"] == MADE and host.do("state", {})["devices"][0]["look"] == MADE)
    # What is changed about it is changed wherever it is used, and one that is deleted makes room for another.
    other = MADE.replace("round", "linear")
    host.do("save_orb", {"id": "a", "name": "", "look": other})
    assert host.do("state", {})["orbs"][0]["name"] == "My orb"
    wait(lambda: guest.do("state", {})["look"] == other)
    assert MADE not in looks() and [s["look"] for s in host.do("state", {})["scenes"]].count(other) == 1
    guest.do("remove_orb", {"id": "a"})
    wait(lambda: other not in looks())
    assert host.do("state", {})["orbs"] == [] and guest.do("state", {})["look"] != host.config["look"]
    for bad in ({"id": "b", "name": "x", "look": "teal"}, {"id": "b", "name": "x", "look": "own:"}, {"id": 5, "name": "x", "look": MADE}):
        with pytest.raises(UserError):
            guest.do("save_orb", bad)
    with pytest.raises(UserError):
        guest.do("remove_orb", {"id": "a"})


def test_an_older_computer_is_not_told_of_orbs_it_cannot_draw(pair):
    host, guest = pair
    wait(lambda: guest.do("state", {})["desk"])
    host.do("save_orb", {"id": "a", "name": "Lava", "look": MADE})
    link = next(iter(host.role.links.values()))
    assert not link.connection.plain
    link.connection.plain = True  # as for one of version 0.23
    host.do("set_look", {"id": None, "look": MADE})
    seen = wait(lambda: (d := guest.do("state", {})["desk"])["look"] in LOOKS and d)
    assert "own:" not in json.dumps(seen)


def test_making_and_editing_scenes(pair):
    host, guest = pair
    pc, mac = host.config["id"], guest.config["id"]
    wait(lambda: guest.do("state", {})["desk"])
    scene = lambda id: next((s for s in host.do("state", {})["scenes"] if s["id"] == id), None)
    host.do("set_sound", {"name": "sound", "changes": {"on": True}})
    guest.do("add_scene", {"id": "mine"})
    assert scene("mine")["name"] == "New scene" and scene("mine")["look"] not in ("ember", "green", "pink")
    assert scene("mine")["sets"] == {"sound": {"on": True, "from": pc, "to": mac}, "mic": {"on": False}}
    guest.do("change_scene", {"id": "mine", "changes": {"name": "  Music  ", "look": "teal", "mic": None}})
    assert (scene("mine")["name"], scene("mine")["look"]) == ("Music", "teal") and "mic" not in scene("mine")["sets"]
    # What is changed while it is on counts at once, and goes back with the rest.
    host.do("use_scene", {"id": "mine"})
    guest.do("change_scene", {"id": "mine", "changes": {"sound": {"on": True, "from": mac, "to": pc}, "mic": {"on": True, "from": mac, "to": pc}}})
    assert routes(host) == [(mac, pc), (mac, pc)]
    guest.do("change_scene", {"id": "mine", "changes": {"mic": None}})
    assert routes(host) == [(mac, pc), None]
    # A new name must not switch on again what was switched off by hand.
    host.do("set_sound", {"name": "sound", "changes": {"on": False}})
    guest.do("change_scene", {"id": "mine", "changes": {"name": "Songs"}})
    assert routes(host) == [None, None]
    guest.do("remove_scene", {"id": "mine"})
    assert host.do("state", {})["scene"] is None and not scene("mine") and routes(host) == [(pc, mac), None]
    for changes in ({"sound": {"on": True, "from": "nobody", "to": pc}}, {"sound": {"on": True, "from": mac, "to": mac}},
                    {"sound": {"on": True, "from": [], "to": pc}}, {"sound": 3}, {"look": "x"}, {"keep_awake": True}, 5):
        with pytest.raises(UserError):
            guest.do("change_scene", {"id": "call", "changes": changes})
    with pytest.raises(UserError):
        guest.do("use_scene", {"id": "mine"})
    # A computer that has gone is left out, also when it is only remembered.
    host.do("use_scene", {"id": "call"})
    host.do("forget_device", {"id": mac})
    host.do("use_scene", {"id": "movie"})
    host.do("use_scene", {"id": None})
    assert routes(host) == [None, None]


def test_seeing_the_other_screen_from_both_ends(pair):
    from PIL import Image
    host, guest = pair
    pc, mac = host.config["id"], guest.config["id"]
    wait(lambda: guest.do("state", {})["desk"])
    text = lambda headers: (headers["X-Status"], headers["X-Cursor"])

    def look(engine, of, seen, width=800):
        about, picture = engine.screens.look(of, seen.get("n", 0), seen.get("cursor", ""), seen.get("status", ""), width)
        seen.update(n=float(about["X-Number"]), cursor=about["X-Cursor"], status=about["X-Status"], detail=about["X-Detail"])
        if picture:
            seen["picture"] = Image.open(io.BytesIO(picture)).convert("RGB")
        return seen

    seen = {}
    wait(lambda: look(host, mac, seen).get("picture"))
    assert seen["picture"].size == (800, 600) and seen["status"] == "live"
    assert guest.do("state", {})["watched_by"] == ["Host"]
    # The cursor comes by itself, as a share of the screen.
    host.do("switch", {"id": mac})
    push(400, 300)
    wait(lambda: look(host, mac, seen)["cursor"] == "0.75,0.75")
    # A window that changes over there is seen here, at another size once that is asked for.
    window = subprocess.Popen(["xterm", "-geometry", "80x30+100+100", "-bg", "#1060f0", "-e", "sleep 20"], env={**os.environ, "DISPLAY": GUEST})
    try:
        wait(lambda: look(host, mac, seen, 1280)["picture"].width == 1280)
        wait(lambda: look(host, mac, seen, 1280)["picture"].getpixel((200, 200))[2] > 200)
    finally:
        window.terminate()
    # The other way round, while the cursor of that computer is away.
    other = {}
    wait(lambda: look(guest, pc, other).get("picture"))
    assert other["picture"].size == (800, 640) and other["cursor"] == ""
    host.do("switch", {"id": None})
    wait(lambda: look(guest, pc, other)["cursor"])
    # Each computer may keep its screen to itself.
    guest.do("set_setting", {"key": "share_screen", "value": False})
    wait(lambda: look(host, mac, seen)["status"] == "failed")
    assert "Guest%20does%20not%20let" in seen["detail"]
    guest.do("set_setting", {"key": "share_screen", "value": True})
    wait(lambda: look(host, mac, seen)["status"] == "live")
    # Nobody looks any more.
    wait(lambda: not host.do("state", {})["watched_by"] and not guest.do("state", {})["watched_by"], 9)
    assert not host.screens.watches and not guest.screens.watches


class Film:
    """A screen that is always moving, for a computer that can make video."""
    area = (0, 0, 1600, 1200)
    opened = []

    def __init__(self, width, near, video=()):
        self.opened.append((width, video))
        self.key, self.number, self.video = True, 0, video

    def take(self, timeout):
        from sidestep.video import Packet
        time.sleep(1 / 60)
        if not self.video:
            return b"picture"
        self.number += 1
        key, self.key = self.key, False
        return [Packet(b"%d" % self.number, self.video[0], key, self.opened[-1][0], 600)]

    def close(self):
        pass


def test_the_other_screen_as_video(pair):
    host, guest = pair
    Film.opened.clear()
    guest.backend.camera = Film
    mac = guest.config["id"]

    class Enough(Exception):
        pass

    def film(video, count=80, width=800, slow=0):
        got, told = [], []

        def send(about, data):
            told.append(about)
            if data:
                got.append((about, data))
                time.sleep(slow)
            if len(got) >= count:
                raise Enough

        with pytest.raises(Enough):
            host.screens.film(mac, width, video, send)
        return got, told

    begun = time.monotonic()
    got, told = film(["hevc", "h264"])
    assert time.monotonic() - begun < 6
    assert Film.opened == [(800, ("hevc", "h264"))]
    assert told[0]["status"] == "starting" and got[0][0]["status"] == "live"
    assert got[0][0]["key"] and got[0][0]["codec"] == "hevc" and got[0][0]["width"] == 800
    numbers = [int(data) for _, data in got]
    assert numbers == list(range(numbers[0], numbers[0] + 80))  # none is missing
    assert any(about["trip"] for about, _ in got)
    # Another window a moment later begins with a picture that stands by itself.
    got, _ = film(["hevc", "h264"], 5)
    assert got[0][0]["key"]
    # A window that has fallen behind goes on with such a picture too, not with a part of the way there.
    got, _ = film(["hevc", "h264"], 6, slow=1.3)
    numbers = [int(data) for _, data in got]
    assert all(b == a + 1 or got[i + 1][0]["key"] for i, (a, b) in enumerate(zip(numbers, numbers[1:])))
    assert numbers[-1] - numbers[0] > 100
    # One that cannot play the first format, at another size, and one that plays none.
    assert film(["h264"], 200, 1280)[0][-1][0]["codec"] == "h264" and Film.opened[-1] == (1280, ("h264",))
    assert film([""], 200, 1280)[0][-1][0]["codec"] == "jpeg"
    # Windows that ask for pictures one by one still get them, at the same time.
    wait(lambda: host.screens.look(mac, 0, "", "live", 800)[1] == b"picture")
    wait(lambda: not host.screens.watches, 9)


def test_one_guest_sees_another_through_the_host(pair, tmp_path, monkeypatch):
    host, guest = pair
    third = make_engine(tmp_path / "t", GUEST, monkeypatch, role="guest", port=PORT, name="Third")
    try:
        host.do("start_pairing", {})
        third.do("pair", {"address": "127.0.0.1", "code": host.do("state", {})["code"]})
        wait(lambda: third.do("state", {})["desk"])
        wait(lambda: third.screens.look(guest.config["id"], 0, "", "live", 800)[1])
        assert guest.do("state", {})["watched_by"] == ["Host"]
        with pytest.raises(Exception):
            wait(lambda: third.screens.look("nobody", 0, "", "", 800)[1], 1.5)
    finally:
        third.stop()


def test_the_camera_of_the_guest_is_used_on_the_host(pair):
    from sidestep.backends.x11 import _Webcam
    from sidestep.webcam import SIZE
    host, guest = pair
    pc, mac = host.config["id"], guest.config["id"]
    wait(lambda: guest.do("state", {})["desk"])
    camera = lambda engine=host: engine.do("state", {})["camera"] if engine is host else engine.do("state", {})["desk"]["camera"]
    assert (camera()["from"], camera()["to"], camera()["status"]) == (mac, pc, "off")
    # Turned on in the window of the other computer.
    guest.do("set_camera", {"changes": {"on": True}})
    wait(lambda: camera(guest)["status"] == "ready" and camera(guest)["names"] == ["Test camera", "Second camera"])
    assert not _Webcam.open, "the camera has to stay off until it is wanted"
    shown = host.backend.shown
    # A program that only lists the cameras does not turn it on.
    shown.wanted = True
    time.sleep(.2)
    shown.wanted = False
    time.sleep(.6)
    assert not _Webcam.open and not shown.pictures
    shown.wanted = True
    wait(lambda: len(shown.pictures) > 10)
    assert len(shown.pictures[-1]) == SIZE[0] * SIZE[1] * 3
    blue, _, red = shown.pictures[-1][:3]
    assert red > 200 and blue < 60
    wait(lambda: camera(guest)["status"] == "live")
    assert not guest.do("state", {})["watched_by"]
    begun = len(shown.pictures)
    time.sleep(1)
    assert len(shown.pictures) - begun > 20
    # Another camera, without stopping.
    host.do("set_camera", {"changes": {"device": "Second camera"}})
    wait(lambda: shown.pictures[-1][0] > 180)
    assert _Webcam.open == 1
    # The program is done with it.
    shown.wanted = False
    wait(lambda: not _Webcam.open, 8)
    wait(lambda: camera()["status"] == "ready")
    host.do("set_camera", {"changes": {"on": False}})
    wait(lambda: host.backend.shown is None)
    assert "turned%20off" in wait(lambda: host.screens.look(mac, 0, "", "starting", 1280, "camera")[0]["X-Detail"])


def test_the_camera_needs_two_different_computers(pair):
    host, guest = pair
    with pytest.raises(UserError):
        host.do("set_camera", {"changes": {"to": guest.config["id"]}})
    wait(lambda: guest.do("state", {})["desk"])
    host.do("set_camera", {"changes": {"from": host.config["id"], "to": guest.config["id"], "on": True}})
    wait(lambda: guest.do("state", {})["desk"]["camera"]["status"] == "ready" and getattr(guest.backend, "shown", None))
    guest.backend.shown.wanted = True
    wait(lambda: len(guest.backend.shown.pictures) > 5)


class Extra:
    """Stands in for the screen that Windows and macOS can have without a monitor."""
    def __init__(self, there=True, allowed=True, place=(1280, 0, 2560, 1600)):
        self.there, self.allowed, self.now, self.asked, self.place, self.broken = there, allowed, None, [], place, False

    def installed(self):
        return self.there

    def ask(self, what):
        time.sleep(.3)
        self.there = self.allowed
        return self.allowed

    def turn_on(self, size, side, scale):
        self.asked.append((size, side, scale and round(scale, 1)))
        if self.broken:
            raise ScreenError("It did not work.")
        self.now = self.place
        return self.now

    def turn_off(self):
        self.now = None

    def area(self):
        return self.now


def test_the_guest_as_a_second_screen(pair):
    host, guest = pair
    mac, second = guest.config["id"], host.role.second
    status = lambda: host.do("state", {})["second"]["status"]
    turn = lambda on, engine=host: engine.do("set_second_screen", {"id": mac, "on": on})
    wait(lambda: guest.do("state", {})["desk"])
    windows, seen = [], []
    guest.on_extend = lambda id_, on: windows.append(on)
    with pytest.raises(UserError, match="Windows PC"):
        turn(True)

    class Screen(Film):
        def __init__(self, width, near, video=()):
            super().__init__(width, near, video)
            self.area = extra.now or (0, 0, 1280, 1024)

    host.backend.camera = Screen
    extra = second.extra = Extra(there=False, allowed=False)

    def window(stop):
        """The window on the guest, for as long as stop does not say so."""
        def send(about, data):
            seen.append(about)
            if stop():
                raise EOFError
        with pytest.raises(EOFError):
            guest.screens.film(host.config["id"], 2560, ["h264"], send, "display")

    # The person says no to installing it.
    turn(True)
    wait(lambda: status() == "installing")
    wait(lambda: status() == "off" and "not installed" in (host.do("state", {})["error"] or ""))
    assert not windows and not extra.asked
    # It is turned off while the system still asks, so the answer no longer matters.
    extra.allowed = True
    turn(True)
    wait(lambda: status() == "installing")
    turn(False)
    windows.clear()  # it was told so, just in case
    wait(lambda: extra.there)
    time.sleep(.3)
    assert status() == "off" and second.id is None and True not in windows
    windows.clear()
    extra.there = False
    # It is installed, and the window opens on the guest. Until that asks, the desktop is as it was.
    extra.allowed = True
    turn(True)
    wait(lambda: windows == [True])
    assert status() == "opening" and not extra.now
    done = threading.Event()
    showing = threading.Thread(target=window, args=(done.is_set,))
    showing.start()
    wait(lambda: status() == "on" and extra.now and any(about.get("codec") for about in seen))
    assert extra.asked == [((2560, 1920), "right", 1.6)]
    assert not host.do("state", {})["watched_by"]
    # The cursor stays on the host: that side leads to the extra screen now, and not to the guest.
    assert host.role._neighbour("right") is None
    # Elsewhere on the desktop, and turned off in the settings of the system.
    extra.now = (-2560, 0, 2560, 1600)
    wait(lambda: second.area == extra.now)
    wait(lambda: status() == "on")
    # The window on the guest is closed by hand.
    guest.loop.call_soon_threadsafe(guest.role.screen_closed, host.config["id"])
    done.set()
    wait(lambda: status() == "off" and not extra.now)
    showing.join(5)
    assert windows == [True, False] and host.role._neighbour("right")
    # Again at once, while the old connection may still be there.
    for _ in range(3):
        turn(True)
        done.clear()
        showing = threading.Thread(target=window, args=(done.is_set,))
        showing.start()
        wait(lambda: status() == "on")
        time.sleep(1.1)
        assert status() == "on"
        done.set()
        turn(False)
        wait(lambda: not extra.now)
        showing.join(5)
    windows[:] = [True, False]
    # Turned on in the window of the guest. What it looks like is up to the person by now. Then the guest goes quiet.
    turn(True, guest)
    done.clear()
    showing = threading.Thread(target=window, args=(done.is_set,))
    showing.start()
    wait(lambda: status() == "on")
    assert extra.asked[-1][2] is None
    done.set()
    wait(lambda: status() == "off" and not extra.now, 15)
    assert windows == [True, False, True, False]
    # Nobody else may ask for it, nor when it is off.
    seen.clear()
    window(lambda: any(about["status"] == "failed" for about in seen))
    assert not extra.now


def test_the_host_as_a_second_screen_of_the_guest(pair, monkeypatch):
    host, guest = pair
    pc, mac, second, lent = host.config["id"], guest.config["id"], host.role.second, guest.role.second
    view = lambda: host.do("state", {})["second"]
    turn = lambda on, engine=host: engine.do("set_second_screen", {"id": pc, "on": on})
    wait(lambda: guest.do("state", {})["desk"])
    monkeypatch.setattr("sidestep.second.GRACE", 1)
    windows, moves = [], []
    host.on_extend = lambda id_, on: windows.append((id_ == mac, on))
    assert not view()["lenders"]
    with pytest.raises(UserError, match="newest Rybbon"):
        turn(True)

    # The guest is 1600 x 1200, and gets one more of 1000 x 800 on its left.
    extra = lent.extra = Extra(place=(-1000, 0, 1000, 800))
    guest.backend.screens = lambda: [(0, 0, 1600, 1200), *([extra.now] if extra.now else [])]
    guest.backend.screen = lambda: (-1000, 0, 2600, 1200) if extra.now else (0, 0, 1600, 1200)
    guest.backend.move = lambda x, y: moves.append((x, y))

    class Screen(Film):
        def __init__(self, width, near, video=()):
            super().__init__(width, near, video)
            self.area = extra.now or (0, 0, 1600, 1200)

    guest.backend.camera = Screen
    guest.loop.call_soon_threadsafe(guest.role.screen_changed, False)
    wait(lambda: view()["lenders"] == [mac])
    showing = []

    def window(number, lasts):
        """The window over the whole screen of the host, until it is closed. Its page can last a little longer."""
        closed = []

        def send(about, data):
            if len(windows) > number:
                closed.append(time.monotonic())
                if closed[-1] - closed[0] >= lasts:
                    raise EOFError
        with pytest.raises(EOFError):
            host.screens.film(mac, 1000, ["h264"], send, "display")

    def show(lasts=0):
        wait(lambda: windows and windows[-1][1])
        showing.append(threading.Thread(target=window, args=(len(windows), lasts)))
        showing[-1].start()

    tool(HOST, "mousemove", 300, 200)
    turn(True)
    wait(lambda: windows == [(True, True)])
    assert view()["status"] == "opening" and view()["id"] == pc and view()["of"] == mac and not extra.now
    show()
    # The cursor goes to where it was, but on the screen of the guest now.
    wait(lambda: view()["status"] == "on" and moves and moves[-1] == (-700, 200))
    assert extra.asked == [((1000, 800), "left", None)] and host.do("state", {})["active"] == mac
    # There is nothing of the host to go to, on the side where it would be.
    role = host.role
    assert role._neighbour("left") is None
    wait(lambda: guest.do("state", {})["desk"]["second"]["status"] == "on")
    # On to the other screen of the guest, and only where the two touch.
    move = lambda dx, dy: tool(HOST, "mousemove_relative", "--", dx, dy)
    move(300, 0), move(300, 0), move(300, 0)
    wait(lambda: moves[-1] == (200, 200))
    for _ in range(4):
        move(0, 250)
    wait(lambda: moves[-1] == (200, 1199))
    move(-300, 0)
    wait(lambda: moves[-1] == (0, 1199))
    for _ in range(3):
        move(0, -200)
    wait(lambda: moves[-1] == (0, 599))
    move(-300, 0)
    wait(lambda: moves[-1] == (-300, 599))
    move(0, 350)
    wait(lambda: moves[-1] == (-300, 799))
    # A screenshot of this screen is up to this computer, which has its mouse and keyboard back until that is over.
    over, snips = [], []
    monkeypatch.setattr(host.backend, "snip", lambda: snips.append(1) or (lambda: bool(over)), raising=False)
    here = lambda: host.do("state", {})["active"]
    for keys in ("Print", "super+shift+s"):
        over.clear()
        tool(HOST, "key", keys)
        wait(lambda: here() is None)
        assert view()["status"] == "on" and abs(cursor(HOST)[0] - 700) < 3 and abs(cursor(HOST)[1] - 799) < 3
        time.sleep(.3)
        assert here() is None and not guest.role.keys
        over.append(1)
        wait(lambda: here() == mac and moves[-1][0] < 0)
        assert abs(moves[-1][0] + 300) < 3
    assert len(snips) == 2
    # The connection drops for a moment. The screen of the host is covered, so the cursor goes back by itself.
    monkeypatch.setattr("sidestep.second.GRACE", 6)  # as it is, since connecting again takes longer than one second
    host.loop.call_soon_threadsafe(role.links[mac].connection.writer.close)
    wait(lambda: here() is None)
    wait(lambda: here() == mac)
    assert view()["status"] == "on"
    monkeypatch.setattr("sidestep.second.GRACE", 1)
    # The person wants the host back.
    tool(HOST, "key", "ctrl+alt+Escape")
    wait(lambda: view()["status"] == "off" and not extra.now and windows[-1] == (True, False))
    assert host.do("state", {})["active"] is None and not view()["of"]
    showing.pop().join(5)
    assert role._neighbour("right") is role.links[mac]
    wait(lambda: role.links[mac].width == 1600)

    # From the window of the guest, while the cursor is there: it stays where it is.
    host.do("switch", {"id": mac})
    wait(lambda: moves[-1] == (800, 600))
    turn(True, guest)
    show()
    wait(lambda: view()["status"] == "on")
    move(10, 0)
    wait(lambda: moves[-1] == (810, 600))
    turn(False, guest)
    wait(lambda: view()["status"] == "off" and not extra.now and role.links[mac].width == 1600)
    move(10, 0)
    wait(lambda: moves[-1] == (820, 600))
    showing.pop().join(5)
    host.do("switch", {})

    # Off and on again, while the page of the first window still asks.
    turn(True)
    show(lasts=3)
    wait(lambda: view()["status"] == "on")
    turn(False)
    wait(lambda: view()["status"] == "off" and not extra.now)
    time.sleep(1)
    turn(True)
    show()
    wait(lambda: view()["status"] == "on")
    turn(False)
    wait(lambda: view()["status"] == "off" and not extra.now)
    showing.pop().join(5), showing.pop().join(5)

    # It does not work, and the window goes away again.
    extra.broken = True
    turn(True)
    show()
    wait(lambda: view()["status"] == "off" and host.do("state", {})["error"] == "It did not work.")
    assert not windows[-1][1] and not extra.now
    showing.pop().join(5)
    extra.broken = False

    # The window is closed by hand.
    turn(True)
    show()
    wait(lambda: view()["status"] == "on")
    host.loop.call_soon_threadsafe(role.screen_closed, mac)
    wait(lambda: view()["status"] == "off" and not extra.now)
    showing.pop().join(5)

    # Nobody shows it any more, although nothing was said: the guest takes it away by itself.
    turn(True)
    show()
    wait(lambda: view()["status"] == "on")
    windows.append((True, False))
    wait(lambda: view()["status"] == "off" and not extra.now, 12)
    showing.pop().join(5)

    # The guest is removed, and the screen of the host is its own again.
    turn(True)
    show()
    wait(lambda: view()["status"] == "on")
    host.do("forget_device", {"id": mac})
    wait(lambda: view()["status"] == "off" and host.do("state", {})["active"] is None and not extra.now)
    showing.pop().join(5)


def main_of(engine):
    """The main computer, once this one is on a desk with everybody there, and done with any change."""
    if engine.handover._task and not engine.handover._task.done():
        return None
    state = engine.do("state", {})
    desk = state if state["role"] == "host" else state["desk"]
    return desk and desk.get("online", True) and all(d["online"] for d in desk["devices"]) and desk["devices"] and desk["id"]


def test_the_main_computer_can_change_and_change_back(pair, monkeypatch):
    host, guest = pair
    h, g = host.config["id"], guest.config["id"]
    guest.config["port"] = PORT + 7  # both are on one computer here
    wait(lambda: main_of(guest) == h)
    host.do("move_device", {"id": g, "x": 1, "y": -1})
    host.do("set_device", {"id": g, "key": "speed", "value": 1.5})
    host.do("set_sound", {"name": "mic", "changes": {"on": False, "from": g, "to": h, "volume": 0.5}})
    guest.do("set_setting", {"key": "edge_delay_ms", "value": 90})
    host.do("save_orb", {"id": "a", "name": "Lava", "look": MADE})
    host.do("set_look", {"id": None, "look": MADE})
    scenes = host.do("state", {})["scenes"]

    guest.do("set_main", {"id": g})  # asked for on the one that becomes it
    wait(lambda: main_of(host) == g and main_of(guest) == g, 15)
    assert (host.config["role"], guest.config["role"]) == ("guest", "host")
    state = guest.do("state", {})
    device = state["devices"][0]
    assert (device["id"], device["name"], device["x"], device["y"], device["speed"]) == (h, "Host", -1, 1, 1.0)
    assert state["scenes"] == scenes and state["edge_delay_ms"] == 90 and state["sound"]["mic"]["volume"] == 0.5
    assert state["look"] == guest.config["look"] and device["look"] == host.config["look"] == MADE and state["orbs"][0]["look"] == MADE

    # The mouse of that one now moves the cursor on the other.
    guest.do("move_device", {"id": h, "x": -1, "y": 0})
    guest.do("set_device", {"id": h, "key": "speed", "value": 0.5})
    monkeypatch.setenv("DISPLAY", GUEST)
    tool(GUEST, "mousemove", 0, 600)
    wait(lambda: active(guest) == h)
    wait(lambda: cursor(HOST)[0] > 980)
    guest.do("switch", {})

    guest.do("set_main", {"id": h})
    wait(lambda: main_of(host) == h and main_of(guest) == h, 15)
    device = host.do("state", {})["devices"][0]
    assert (device["x"], device["y"], device["speed"]) == (1, 0, 1.5)  # as it was here before
    host.do("set_main", {"id": g})
    wait(lambda: main_of(host) == g and main_of(guest) == g, 15)
    assert guest.do("state", {})["devices"][0]["speed"] == 0.5


def test_the_main_computer_stays_when_the_other_cannot_take_over(pair, monkeypatch):
    host, guest = pair
    h, g = host.config["id"], guest.config["id"]
    monkeypatch.setattr(guest.backend, "problem", lambda: "blocked")
    with pytest.raises(UserError, match="may not use its own"):
        host.do("set_main", {"id": g})
    monkeypatch.setattr(guest.backend, "problem", lambda: None)
    monkeypatch.setattr(handover, "WAIT", 2)
    monkeypatch.setattr(guest, "fingerprint", "0" * 64)  # so that this one will not trust it, and they do not meet
    guest.config["port"] = PORT + 7
    host.do("set_main", {"id": g})
    wait(lambda: "could not take over" in (host.do("state", {}).get("error") or ""), 15)
    wait(lambda: main_of(host) == h and main_of(guest) == h, 20)
    assert (host.config["role"], guest.config["role"]) == ("host", "guest")
    # The same goes for one that cannot even begin.
    monkeypatch.setattr(guest.backend, "watch_shortcuts", lambda emit: 1 / 0)
    host.do("set_main", {"id": g})
    wait(lambda: host.config["role"] == "guest")
    wait(lambda: main_of(host) == h and main_of(guest) == h, 20)


def test_a_third_computer_follows_the_new_main_one(pair, tmp_path, monkeypatch):
    host, guest = pair
    guest.config["port"] = PORT + 7
    third = make_engine(tmp_path / "t", GUEST, monkeypatch, role="guest", port=PORT, name="Third")
    try:
        host.do("start_pairing", {})
        third.do("pair", {"address": "127.0.0.1", "code": host.do("state", {})["code"]})
        g = guest.config["id"]
        wait(lambda: len(host.role.links) == 2)
        host.do("set_main", {"id": g})
        wait(lambda: all(main_of(one) == g for one in (host, guest, third)), 15)
        wait(lambda: list(third.config["hosts"]) == [g])
        assert len(guest.do("state", {})["devices"]) == 2
    finally:
        third.stop()
