import io
import os
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path

from Xlib import X, display
from Xlib.ext import xfixes, xtest

from .. import keymap

BUTTONS = {1: "left", 2: "middle", 3: "right", 8: "back", 9: "forward"}
BUTTON_CODES = {name: code for code, name in BUTTONS.items()}
WHEEL = {4: (0, 120), 5: (0, -120), 6: (-120, 0), 7: (120, 0)}
ANY_BUTTON = X.Button1Mask | X.Button2Mask | X.Button3Mask


class X11Backend:
    os_name = "linux"
    autorepeats = True

    def __init__(self):
        self._display = display.Display()
        self._root = self._display.screen().root
        self._grabber = None
        self._scroll = [0, 0]
        self._names = keymap.invert(keymap.X11)
        self._watch = display.Display()  # hears about every clipboard change
        self._watch.xfixes_query_version()
        root = self._watch.screen().root
        self._watch.xfixes_select_selection_input(
            root, self._watch.get_atom("CLIPBOARD"), xfixes.XFixesSetSelectionOwnerNotifyMask)
        self._watch.sync()
        self._changes = 0

    def problem(self):
        if os.environ.get("WAYLAND_DISPLAY"):
            return (
                "This desktop session uses Wayland, which blocks input sharing. "
                "Log out and choose an X11 (Xorg) session on the login screen."
            )
        if not shutil.which("xclip"):
            return "Install the xclip package to share the clipboard."
        return None

    def screen(self):
        g = self._root.get_geometry()
        return (0, 0, g.width, g.height)

    def cursor(self):
        p = self._root.query_pointer()
        return (p.root_x, p.root_y)

    def buttons_down(self):
        return bool(self._root.query_pointer().mask & ANY_BUTTON)

    def warp(self, x, y):
        self._root.warp_pointer(int(x), int(y))
        self._display.sync()

    def grab(self, emit):
        grabber = _Grabber(emit, self._names)
        if grabber.begin():
            self._grabber = grabber
            return True
        return False

    def ungrab(self):
        if self._grabber:
            self._grabber.end()
            self._grabber = None

    def still_grabbed(self):
        return True  # X11 keeps a grab until it is given up

    def keep_awake(self, on):
        pass  # not on Linux yet

    def battery(self):
        for folder in Path("/sys/class/power_supply").glob("BAT*"):
            try:
                return {"percent": min(100, int((folder / "capacity").read_text())),
                        "charging": (folder / "status").read_text().strip() != "Discharging"}
            except (OSError, ValueError):
                pass
        return None

    def camera(self, width, near):
        return _Camera(width, self._display.get_display_name())

    # Cameras, for the tests

    def webcams(self):
        return ["Test camera", "Second camera"]

    def webcam(self, name):
        return _Webcam(name)

    def virtual_camera(self, folder):
        self.shown = _Shown()
        return self.shown

    def forget_camera(self, folder):
        self.shown = None

    def full_screen(self):
        atom = self._display.get_atom
        active = self._root.get_full_property(atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
        if not active or not active.value[0]:
            return False
        state = self._display.create_resource_object("window", active.value[0]).get_full_property(
            atom("_NET_WM_STATE"), X.AnyPropertyType)
        return bool(state) and atom("_NET_WM_STATE_FULLSCREEN") in state.value

    def locked(self):
        return False

    def lock(self):
        subprocess.Popen(["loginctl", "lock-session"])

    def watch_shortcuts(self, emit):
        return _Shortcuts(emit, self._names).stop

    def _fake(self, kind, detail=0, **kw):
        xtest.fake_input(self._display, kind, detail, **kw)
        self._display.flush()

    def move(self, x, y):
        self._fake(X.MotionNotify, x=int(x), y=int(y))

    def button(self, name, down):
        self._fake(X.ButtonPress if down else X.ButtonRelease, BUTTON_CODES[name])

    def scroll(self, dx, dy):
        for axis, amount, positive, negative in ((0, dx, 7, 6), (1, dy, 4, 5)):
            self._scroll[axis] += amount
            while abs(self._scroll[axis]) >= 120:
                up = self._scroll[axis] > 0
                self._scroll[axis] -= 120 if up else -120
                self._fake(X.ButtonPress, positive if up else negative)
                self._fake(X.ButtonRelease, positive if up else negative)

    def key(self, name, down):
        code = keymap.X11.get(name)
        if code:
            self._fake(X.KeyPress if down else X.KeyRelease, code)

    def clipboard_token(self):
        while self._watch.pending_events():
            self._watch.next_event()
            self._changes += 1
        return self._changes

    @staticmethod
    def _xclip(*args):
        try:
            r = subprocess.run(
                ["xclip", "-selection", "clipboard", "-o", *args],
                capture_output=True, timeout=1,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def _read(self, kind):
        # Some programs answer any request with whatever they hold, so ask
        # what is on offer before believing it.
        offered = (self._xclip("-t", "TARGETS") or b"").split()
        return self._xclip("-t", kind) if kind.encode() in offered else None

    def get_clipboard(self):
        raw = self._read("UTF8_STRING")
        return None if raw is None else raw.decode("utf-8", "replace")

    def get_image(self):
        return self._read("image/png") or None

    def set_image(self, png):
        self._own(png, "-t", "image/png")

    def clipboard_is_secret(self):
        return b"x-kde-passwordManagerHint" in (self._xclip("-t", "TARGETS") or b"")

    def set_clipboard(self, text):
        self._own(text.encode())

    @staticmethod
    def _own(data, *args):
        try:
            subprocess.run(
                ["xclip", "-selection", "clipboard", "-i", *args], input=data,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass


class _Shortcuts:
    def __init__(self, emit, names):
        self.emit, self.d = emit, display.Display()
        self.digits = {code: int(name[-1]) for code, name in names.items() if name.startswith("Digit")}
        for code in self.digits:
            for locks in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):  # Caps Lock and Num Lock
                self.d.screen().root.grab_key(
                    code, X.ControlMask | X.Mod1Mask | locks, False, X.GrabModeAsync, X.GrabModeAsync)
        self.d.sync()
        self.stop_read, self.stop_write = os.pipe()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        os.write(self.stop_write, b"x")
        self.thread.join(2)

    def _run(self):
        while True:
            while self.d.pending_events():
                event = self.d.next_event()
                if event.type == X.KeyPress and event.detail in self.digits:
                    self.d.ungrab_keyboard(X.CurrentTime)  # so that a grab of our own can follow
                    self.d.sync()
                    self.emit(self.digits[event.detail])
            ready, _, _ = select.select([self.d.fileno(), self.stop_read], [], [])
            if self.stop_read in ready:
                self.d.close()
                os.close(self.stop_read)
                os.close(self.stop_write)
                return


class _Grabber:
    """Holds the X pointer and keyboard on its own connection and thread."""

    def __init__(self, emit, names):
        self.emit, self.names = emit, names

    def begin(self):
        self.d = display.Display()
        self.root = self.d.screen().root
        g = self.root.get_geometry()
        self.center = (g.width // 2, g.height // 2)
        pixmap = self.root.create_pixmap(1, 1, 1)
        gc = pixmap.create_gc(foreground=0)
        pixmap.fill_rectangle(gc, 0, 0, 1, 1)
        blank = pixmap.create_cursor(pixmap, (0, 0, 0), (0, 0, 0), 0, 0)
        mask = X.ButtonPressMask | X.ButtonReleaseMask | X.PointerMotionMask

        # An open menu holds its own grab. Give it a moment, then give up.
        for _ in range(5):
            pointer = self.root.grab_pointer(
                False, mask, X.GrabModeAsync, X.GrabModeAsync, X.NONE, blank, X.CurrentTime)
            keyboard = self.root.grab_keyboard(
                False, X.GrabModeAsync, X.GrabModeAsync, X.CurrentTime)
            if pointer == X.GrabSuccess and keyboard == X.GrabSuccess:
                break
            self.d.ungrab_pointer(X.CurrentTime)
            self.d.ungrab_keyboard(X.CurrentTime)
            self.d.sync()
            time.sleep(0.02)
        else:
            self.d.close()
            return False

        p = self.root.query_pointer()
        self.last = (p.root_x, p.root_y)
        self._recenter()
        self.stop_read, self.stop_write = os.pipe()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return True

    def end(self):
        os.write(self.stop_write, b"x")
        if self.thread is not threading.current_thread():
            self.thread.join(2)

    def _recenter(self):
        self.root.warp_pointer(*self.center)
        self.d.flush()
        self.warping = True

    def _run(self):
        try:
            while True:
                while self.d.pending_events():
                    self._handle(self.d.next_event())
                ready, _, _ = select.select([self.d.fileno(), self.stop_read], [], [])
                if self.stop_read in ready:
                    return
        finally:
            self.d.ungrab_pointer(X.CurrentTime)
            self.d.ungrab_keyboard(X.CurrentTime)
            self.d.sync()
            self.d.close()
            os.close(self.stop_read)
            os.close(self.stop_write)

    def _handle(self, e):
        if e.type == X.MotionNotify:
            pos = (e.root_x, e.root_y)
            if self.warping and pos == self.center:
                # Our own warp back to the middle, not the user's hand.
                self.warping = False
                self.last = pos
                return
            dx, dy = pos[0] - self.last[0], pos[1] - self.last[1]
            self.last = pos
            if dx or dy:
                self.emit("motion", dx, dy)
            far = max(abs(pos[0] - self.center[0]), abs(pos[1] - self.center[1]))
            if far > min(self.center) // 2 and not self.warping:
                self._recenter()
        elif e.type in (X.ButtonPress, X.ButtonRelease):
            down = e.type == X.ButtonPress
            if e.detail in WHEEL:
                if down:
                    self.emit("scroll", *WHEEL[e.detail])
            elif e.detail in BUTTONS:
                self.emit("button", BUTTONS[e.detail], down)
        elif e.type == X.KeyPress:
            if e.detail in self.names:
                self.emit("key", self.names[e.detail], True)
        elif e.type == X.KeyRelease:
            if self._is_repeat(e):
                self.d.next_event()
            elif e.detail in self.names:
                self.emit("key", self.names[e.detail], False)

    def _is_repeat(self, release):
        """X reports auto-repeat as a release and press with the same timestamp."""
        if not self.d.pending_events():
            select.select([self.d.fileno()], [], [], 0.001)
        if not self.d.pending_events():
            return False
        # python-xlib has no peek; its queue is a plain list.
        following = self.d.display.event_queue[0]
        return (
            following.type == X.KeyPress
            and following.detail == release.detail
            and following.time - release.time < 2
        )


class _Webcam:
    open = 0

    def __init__(self, name):
        self._name, self._n = name, 0
        _Webcam.open += 1

    def take(self, timeout):
        from PIL import Image
        time.sleep(1 / 30)
        self._n += 1
        out = io.BytesIO()
        Image.new("RGB", (1280, 720), (30, 60, 200) if self._name == "Second camera" else (220, 90, 40)).save(out, "JPEG")
        return out.getvalue()

    def close(self):
        _Webcam.open -= 1


class _Shown:
    """What other programs would see."""
    wanted = False

    def __init__(self):
        self.pictures = []

    def used(self):
        return self.wanted

    def send(self, pixels):
        self.pictures.append(pixels)

    def close(self):
        pass


class _Camera:
    """Looks at the whole screen, and hands over a picture when it is not the same as before."""

    def __init__(self, width, name):
        self._width, self._display, self._last = width, display.Display(name), None
        g = self._display.screen().root.get_geometry()
        self.area = 0, 0, g.width, g.height

    def take(self, timeout):
        from PIL import Image

        from ..screens import shrink
        size = self.area[2:]
        data = self._display.screen().root.get_image(0, 0, *size, X.ZPixmap, 0xFFFFFFFF).data
        if data == self._last:
            time.sleep(min(timeout, .1))
            return None
        self._last = data
        return shrink(Image.frombuffer("RGBX", size, data, "raw", "RGBX", 0, 1), self._width)

    def close(self):
        self._display.close()
