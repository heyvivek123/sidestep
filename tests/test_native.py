"""Checks the macOS and Windows backends on the real system."""

import io
import sys
import threading
import time

import pytest

if sys.platform not in ("win32", "darwin"):
    pytest.skip("only for macOS and Windows", allow_module_level=True)

from sidestep import autostart, backends


@pytest.fixture(scope="module")
def backend():
    return backends.load()


def test_text_clipboard(backend):
    before = backend.clipboard_token()
    backend.set_clipboard("héllo\nworld ✓")
    assert backend.get_clipboard() == "héllo\nworld ✓"
    assert backend.clipboard_token() != before
    assert not backend.clipboard_is_secret()


def test_image_clipboard(backend):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 60)).save(out, "PNG")
    backend.set_image(out.getvalue())
    assert not backend.get_clipboard()
    image = Image.open(io.BytesIO(backend.get_image())).convert("RGB")
    assert image.size == (40, 30) and image.getpixel((5, 5)) == (200, 30, 60)


def test_image_copied_by_another_program(backend):
    from PIL import Image
    picture = Image.new("RGB", (40, 30), (10, 200, 60))
    if sys.platform == "win32":
        from sidestep.backends.windows import CF_DIB
        out = io.BytesIO()
        picture.save(out, "DIB")
        backend._set({CF_DIB: out.getvalue()})
    else:
        from AppKit import NSPasteboard, NSPasteboardTypeTIFF
        from Foundation import NSData
        out = io.BytesIO()
        picture.save(out, "TIFF")
        board = NSPasteboard.generalPasteboard()
        board.clearContents()
        raw = out.getvalue()
        board.setData_forType_(NSData.dataWithBytes_length_(raw, len(raw)), NSPasteboardTypeTIFF)
    image = Image.open(io.BytesIO(backend.get_image())).convert("RGB")
    assert image.size == (40, 30)
    assert all(abs(a - b) < 40 for a, b in zip(image.getpixel((5, 5)), (10, 200, 60)))


def test_autostart():
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    autostart.set_enabled(False)
    assert not autostart.is_enabled()


def test_input(backend):
    if backend.problem():
        pytest.skip(backend.problem())
    left, top, width, height = backend.screen()
    assert width > 0 and height > 0
    backend.move(left + 200, top + 150)
    time.sleep(0.2)
    assert [round(v) for v in backend.cursor()] == [left + 200, top + 150]

    seen = []
    assert backend.grab(lambda *event: seen.append(event))
    try:
        time.sleep(0.2)
        for name in ("KeyA", "ShiftLeft"):
            backend.key(name, True)
            backend.key(name, False)
        backend.button("left", True)
        backend.button("left", False)
        time.sleep(0.5)
    finally:
        backend.ungrab()
    assert [e for e in seen if e[0] != "motion"] == [
        ("key", "KeyA", True), ("key", "KeyA", False),
        ("key", "ShiftLeft", True), ("key", "ShiftLeft", False),
        ("button", "left", True), ("button", "left", False)]


def test_notices_when_capturing_stops(backend):
    if backend.problem():
        pytest.skip(backend.problem())
    left, top, width, height = backend.screen()
    assert backend.grab(lambda *event: None)
    try:
        backend.move(left + 30, top + 30)  # held back, so the real cursor stays put
        time.sleep(0.3)
        assert backend.still_grabbed()
        if sys.platform == "win32":
            backend._hooks.end()  # what Windows does to hooks that answer too slowly
            backend.move(left + 30, top + 30)
            time.sleep(0.3)
            assert not backend.still_grabbed()
    finally:
        backend.ungrab()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows")
def test_the_hand_moves_the_other_cursor_and_nothing_else(backend):
    """Held in place, moves back and forth add up to nothing, and a program that moves along is left out."""
    seen = []
    assert backend.grab(lambda *event: seen.append(event))
    hooks = backend._hooks
    try:
        time.sleep(.2)
        for step in (1, 3, 40):
            for sign in (1, -1) * 40:
                backend._mouse(0x0001, sign * step, -sign * step)
        time.sleep(.5)
        moves = [e[1:] for e in seen if e[0] == "motion"]
        print("moves", len(moves), "in all", [sum(m[i] for m in moves) for i in (0, 1)])
        # Windows speeds the pointer up after the first few, so it is not nothing, but far from a pixel each time.
        assert len(moves) >= 100 and all(abs(sum(m[i] for m in moves)) < len(moves) / 3 for i in (0, 1))
        assert backend.still_grabbed()
        seen.clear()
        hooks._moved(5, 0, 0)
        hooks._moved(3, -1, 1)
        assert seen == [("motion", 5, 0)]
    finally:
        backend.ungrab()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows")
def test_a_hand_that_goes_on_while_crossing_does_not_pull(backend):
    """The mouse moves right the whole time that it is being captured. After that, back and forth adds up to nothing."""
    pulls = []
    for _ in range(60):  # it goes wrong once in a while only
        seen, going = [], threading.Event()
        going.set()

        def push():
            while going.is_set():
                backend._mouse(0x0001, 7, -2)
        hand = threading.Thread(target=push)
        hand.start()
        try:
            assert backend.grab(lambda *event: seen.append(event))
            going.clear()
            hand.join()
            time.sleep(.05)
            seen.clear()
            for sign in (1, -1) * 10:
                backend._mouse(0x0001, sign, sign)
            time.sleep(.05)
            pulls.append(tuple(sum(e[i] for e in seen if e[0] == "motion") for i in (1, 2)))
        finally:
            going.clear()
            hand.join()
            backend.ungrab()
    print("pulls", pulls)
    assert all(max(map(abs, pull)) <= 2 for pull in pulls)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows hides the cursor")
def test_cursor_is_unknown_on_the_lock_screen(backend, monkeypatch):
    from sidestep.backends import windows
    monkeypatch.setattr(windows, "GetCursorPos", lambda point: 0)
    assert backend.cursor() is None
    assert not backend.still_grabbed()


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS")
def test_the_mouse_is_given_back_on_the_lock_screen(backend, monkeypatch):
    if not backend.grab(lambda *a: None):
        pytest.skip("no permission")
    try:
        assert backend.still_grabbed()
        time.sleep(.6)
        monkeypatch.setattr(type(backend), "locked", lambda self: True)
        assert not backend.still_grabbed()
    finally:
        backend.ungrab()


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS")
def test_screen_is_remembered_while_the_displays_sleep(backend, monkeypatch):
    from sidestep.backends import macos
    before = backend.screen()
    monkeypatch.setattr(macos.Q, "CGGetActiveDisplayList", lambda *a: (0, (), 0))
    assert backend.screen() == before


def test_sleep_and_lock_screen(backend):
    backend.keep_awake(True)
    backend.keep_awake(False)
    assert backend.full_screen() in (True, False)
    assert backend.locked() is False
    if sys.platform == "darwin":
        import ctypes
        assert ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login").SACLockScreenImmediate


def test_shortcuts(backend):
    pressed = []
    stop = backend.watch_shortcuts(pressed.append)
    try:
        if sys.platform == "win32":  # a Mac needs the app's own event loop for this
            for down in (True, False):
                for name in ("ControlLeft", "AltLeft", "Digit2"):
                    backend.key(name, down)
            time.sleep(0.5)
            assert pressed == [2]
    finally:
        stop()


def test_finds_the_systems_certificates():
    import urllib.error
    from sidestep import updates
    try:
        updates._open("https://api.github.com/").close()
    except urllib.error.HTTPError:
        pass  # it answered, which is all that matters here


def test_battery(backend):
    power = backend.battery()
    assert power is None or (0 <= power["percent"] <= 100 and isinstance(power["charging"], bool))


@pytest.mark.skipif(sys.platform != "darwin", reason="for a Mac")
def test_the_menu_bar_has_the_icon_of_rybbon():
    from sidestep.tray import menu_icon

    image = menu_icon()
    assert image.isValid() and image.isTemplate()  # so macOS makes it white or black to suit the bar
    assert tuple(image.size()) == (18, 18)
