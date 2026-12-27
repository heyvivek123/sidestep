import ctypes
import io
import os
import threading
import time
from ctypes import wintypes as w

from PIL import Image

from .. import keymap
from . import volume

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD),
                ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _INPUTUNION)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", w.DWORD), ("scanCode", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


def _declare(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments
    return function


SendInput = _declare(user32, "SendInput", w.UINT, w.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
SetHook = _declare(user32, "SetWindowsHookExW", w.HANDLE, ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD)
Unhook = _declare(user32, "UnhookWindowsHookEx", w.BOOL, w.HANDLE)
CallNext = _declare(user32, "CallNextHookEx", LRESULT, w.HANDLE, ctypes.c_int, w.WPARAM, w.LPARAM)
GetMessage = _declare(user32, "GetMessageW", ctypes.c_int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
PostThreadMessage = _declare(user32, "PostThreadMessageW", w.BOOL, w.DWORD, w.UINT, w.WPARAM, w.LPARAM)
GetCursorPos = _declare(user32, "GetCursorPos", w.BOOL, ctypes.POINTER(w.POINT))
GetAsyncKeyState = _declare(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
MapVirtualKey = _declare(user32, "MapVirtualKeyW", w.UINT, w.UINT, w.UINT)
OpenClipboard = _declare(user32, "OpenClipboard", w.BOOL, w.HWND)
SetClipboardData = _declare(user32, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)
GetClipboardData = _declare(user32, "GetClipboardData", w.HANDLE, w.UINT)
CreateWindow = _declare(user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                        *[ctypes.c_int] * 4, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
DestroyWindow = _declare(user32, "DestroyWindow", w.BOOL, w.HWND)
RegisterFormat = _declare(user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
GlobalAlloc = _declare(kernel32, "GlobalAlloc", w.HGLOBAL, w.UINT, ctypes.c_size_t)
GlobalLock = _declare(kernel32, "GlobalLock", w.LPVOID, w.HGLOBAL)
GlobalUnlock = _declare(kernel32, "GlobalUnlock", w.BOOL, w.HGLOBAL)
GlobalFree = _declare(kernel32, "GlobalFree", w.HGLOBAL, w.HGLOBAL)
GlobalSize = _declare(kernel32, "GlobalSize", ctypes.c_size_t, w.HGLOBAL)
GetCurrentThread = _declare(kernel32, "GetCurrentThread", w.HANDLE)
SetThreadPriority = _declare(kernel32, "SetThreadPriority", w.BOOL, w.HANDLE, ctypes.c_int)
ForegroundWindow = _declare(user32, "GetForegroundWindow", w.HWND)
MonitorFromWindow = _declare(user32, "MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
MonitorInfo = _declare(user32, "GetMonitorInfoW", w.BOOL, w.HMONITOR, w.LPVOID)
MonitorSeen = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
EnumMonitors = _declare(user32, "EnumDisplayMonitors", w.BOOL, w.HDC, w.LPVOID, MonitorSeen, w.LPARAM)
WindowRect = _declare(user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
WindowLong = _declare(user32, "GetWindowLongW", w.LONG, w.HWND, ctypes.c_int)
ClassName = _declare(user32, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
RegisterHotKey = _declare(user32, "RegisterHotKey", w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT)
KeyboardLayout = _declare(user32, "GetKeyboardLayout", w.HKL, w.DWORD)
ToUnicode = _declare(user32, "ToUnicodeEx", ctypes.c_int, w.UINT, w.UINT, ctypes.c_char_p, w.LPWSTR,
                     ctypes.c_int, w.UINT, w.HKL)
ExecutionState = _declare(kernel32, "SetThreadExecutionState", w.DWORD, w.DWORD)
QuerySession = _declare(ctypes.WinDLL("wtsapi32"), "WTSQuerySessionInformationW", w.BOOL, w.HANDLE, w.DWORD,
                        ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.DWORD))
FreeSession = _declare(ctypes.WinDLL("wtsapi32"), "WTSFreeMemory", None, ctypes.c_void_p)
GetModuleHandle = _declare(kernel32, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)

CF_UNICODETEXT = 13
CF_DIB = 8
WM_QUIT = 0x0012

# message -> (button, down); the X buttons are resolved from mouseData
BUTTON_MESSAGES = {
    0x0201: ("left", True), 0x0202: ("left", False),
    0x0204: ("right", True), 0x0205: ("right", False),
    0x0207: ("middle", True), 0x0208: ("middle", False),
    0x020B: (None, True), 0x020C: (None, False),
}
# button -> (down flag, up flag, mouseData)
BUTTON_FLAGS = {
    "left": (0x0002, 0x0004, 0), "right": (0x0008, 0x0010, 0), "middle": (0x0020, 0x0040, 0),
    "back": (0x0080, 0x0100, 1), "forward": (0x0080, 0x0100, 2),
}
# NumLock and Pause share a scancode, so these two travel by virtual key.
VK_ONLY = {"NumLock": 0x90, "Pause": 0x13}
VK_NAMES = {vk: name for name, vk in VK_ONLY.items()}


def _be_dpi_aware():
    """Work in real pixels on scaled displays."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        user32.SetProcessDPIAware()


class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
    _fields_ = [("Version", w.ULONG), ("ControlMask", w.ULONG), ("StateMask", w.ULONG)]


SetProcessInformation = _declare(
    kernel32, "SetProcessInformation", w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
SetPriorityClass = _declare(kernel32, "SetPriorityClass", w.BOOL, w.HANDLE, w.DWORD)


def _stay_responsive():
    """Keep full speed and precise timers while the window is hidden."""
    process = w.HANDLE(-1)  # this process
    SetPriorityClass(process, 0x8000)  # above normal
    ctypes.WinDLL("winmm").timeBeginPeriod(1)
    # Opt out of the slowdown and coarse timers that Windows 11 gives hidden apps.
    state = PROCESS_POWER_THROTTLING_STATE(1, 0x1 | 0x4, 0)
    SetProcessInformation(process, 4, ctypes.byref(state), ctypes.sizeof(state))


class WindowsBackend:
    os_name = "windows"
    autorepeats = False

    def __init__(self):
        _be_dpi_aware()
        _stay_responsive()
        volume.unmute()  # in case the last run ended before it could
        self._hooks = None
        self._parked = None
        self._settled = self._moves = 0  # when it was last put there, and how often the mouse had moved by then
        self._secret_format = RegisterFormat("ExcludeClipboardContentFromMonitorProcessing")
        self._png_format = RegisterFormat("PNG")

    def problem(self):
        return None

    def screen(self):
        return tuple(user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))

    def screens(self):
        """Each as (left, top, width, height), the main one first."""
        found = []

        @MonitorSeen
        def seen(monitor, context, rect, _):
            r = rect.contents
            found.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
            return True

        EnumMonitors(None, None, seen, 0)
        return sorted(found, key=lambda place: place[:2] != (0, 0))

    def cursor(self):
        """None while Windows hides it: on the lock screen and at administrator prompts."""
        point = w.POINT()
        return (point.x, point.y) if GetCursorPos(ctypes.byref(point)) else None

    def buttons_down(self):
        return any(GetAsyncKeyState(vk) & 0x8000 for vk in (1, 2, 4))

    def warp(self, x, y):
        user32.SetCursorPos(int(x), int(y))

    def grab(self, emit):
        hooks = _Hooks(emit)
        if hooks.begin():
            self._hooks = hooks
            self._parked = hooks.parked = user32.GetSystemMetrics(0) // 2, user32.GetSystemMetrics(1) // 2
            self._park()
            return True
        hooks.end()
        return False

    def still_grabbed(self):
        """Windows can drop the hooks without a word. The cursor, which they hold
        in place, then starts to move."""
        here = self.cursor()
        held = bool(here and self._parked) and max(abs(a - b) for a, b in zip(here, self._parked)) <= 2
        if held and self._hooks and time.monotonic() - self._settled > 1 and self._hooks.seen["moves"] != self._moves:
            self._park()
        return held

    def _park(self):
        """Hold the cursor in the middle, and have Windows count from there. A last movement that got through while the
        hooks were starting is otherwise part of every one after it, and pulls the cursor over there to that side. So
        this comes after them, now and then again, and by way of another place, as Windows may skip one where it is."""
        x, y = self._parked
        self.warp(x + 1, y)
        self.warp(x, y)
        self._settled, self._moves = time.monotonic(), self._hooks.seen["moves"]

    def ungrab(self):
        if self._hooks:
            self._hooks.end()
            self._hooks = None

    @staticmethod
    def _mouse(flags, dx=0, dy=0, data=0):
        event = INPUT(type=0)
        event.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))

    def move(self, x, y):
        left, top, width, height = self.screen()
        self._mouse(0x0001 | 0x8000 | 0x4000,  # move, absolute, whole desktop
                    ((int(x) - left) * 65536 + 32768) // width,
                    ((int(y) - top) * 65536 + 32768) // height)

    def button(self, name, down):
        press, release, data = BUTTON_FLAGS[name]
        self._mouse(press if down else release, data=data)

    def scroll(self, dx, dy):
        if dy:
            self._mouse(0x0800, data=int(dy))
        if dx:
            self._mouse(0x1000, data=int(dx))

    def key(self, name, down):
        flags = 0 if down else 0x0002
        event = INPUT(type=1)
        if name in VK_ONLY:
            event.ki = KEYBDINPUT(VK_ONLY[name], 0, flags, 0, 0)
        elif name in keymap.WINDOWS:
            code = keymap.WINDOWS[name]
            extended = 0x0001 if code > 0xFF else 0
            event.ki = KEYBDINPUT(0, code & 0xFF, flags | 0x0008 | extended, 0, 0)
        else:
            return
        SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))

    def snip(self):
        """Let the person take a screenshot the way Windows does. Gives a function that tells whether that is over:
        there is something new on the clipboard, or they pressed Escape."""
        before = self.clipboard_token()
        GetAsyncKeyState(0x1B)  # forget an earlier press
        os.startfile("ms-screenclip:")
        return lambda: self.clipboard_token() != before or bool(GetAsyncKeyState(0x1B) & 0x8001)

    def keep_awake(self, on):
        ExecutionState(0x80000000 | (0x1 | 0x2 if on else 0))  # until further notice: system, display

    def battery(self):
        class PowerStatus(ctypes.Structure):
            _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                        ("saver", ctypes.c_ubyte), ("left", w.DWORD), ("full", w.DWORD)]

        power = PowerStatus()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power)) or power.flag & 128 or power.percent > 100:
            return None
        return {"percent": power.percent, "charging": power.ac == 1}

    def camera(self, width, near, video=()):
        from .winscreen import Camera
        return Camera(width, near, video)

    def has_cable_setup(self):
        from . import wincable
        return wincable.SETUP.exists()

    def install_cable(self):
        from . import windisplay
        return windisplay.ask("install", "cable")

    def extra_screen(self):
        """What makes a screen that is not there, if this copy has it."""
        from . import windisplay
        return windisplay if windisplay.SOURCE.exists() or windisplay.installed() else None

    def webcams(self):
        return []  # it only uses the cameras of others

    def virtual_camera(self):
        from .wincam import Camera
        return Camera()

    def forget_camera(self):
        from .wincam import forget
        forget()

    def full_screen(self):
        window = ForegroundWindow()
        name = ctypes.create_unicode_buffer(64)
        ClassName(window, name, 64)
        rect, info = w.RECT(), (w.DWORD * 10)(40)  # MONITORINFO: size, bounds, work area, flags
        if (name.value in ("", "Progman", "WorkerW") or not WindowRect(window, ctypes.byref(rect))
                or not MonitorInfo(MonitorFromWindow(window, 2), info)):
            return False
        titled = WindowLong(window, -16) & 0xC00000 == 0xC00000  # a maximised window still has its title
        return not titled and (rect.left, rect.top, rect.right, rect.bottom) == tuple(
            ctypes.c_long(v).value for v in info[1:5])

    def locked(self):
        found, size = ctypes.c_void_p(), w.DWORD()
        if not QuerySession(None, 0xFFFFFFFF, 25, ctypes.byref(found), ctypes.byref(size)):
            return False
        try:  # WTSINFOEX: level, padding, session, state, then 0 for locked and 1 for not
            return size.value >= 20 and ctypes.cast(found, ctypes.POINTER(ctypes.c_long))[4] == 0
        finally:
            FreeSession(found)

    def lock(self):
        user32.LockWorkStation()

    def watch_shortcuts(self, emit):
        shortcuts = _Shortcuts(emit)
        return shortcuts.stop

    def clipboard_token(self):
        return user32.GetClipboardSequenceNumber()

    @staticmethod
    def _open_clipboard(window=None):
        for _ in range(10):  # another program may have it open for a moment
            if OpenClipboard(window):
                return True
            time.sleep(0.01)
        return False

    def clipboard_is_secret(self):
        return bool(user32.IsClipboardFormatAvailable(self._secret_format))

    def _get(self, *formats):
        """Return (format, bytes) for the first format on the clipboard."""
        if not self._open_clipboard():
            return None
        try:
            for wanted in formats:
                handle = GetClipboardData(wanted)
                pointer = handle and GlobalLock(handle)
                if pointer:
                    try:
                        return wanted, ctypes.string_at(pointer, GlobalSize(handle))
                    finally:
                        GlobalUnlock(handle)
            return None
        finally:
            user32.CloseClipboard()

    def _set(self, contents):
        # The clipboard needs an owner window or Windows refuses the data.
        window = CreateWindow(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        try:
            if not self._open_clipboard(window):
                return
            try:
                user32.EmptyClipboard()
                for kind, raw in contents.items():
                    handle = GlobalAlloc(0x0002, len(raw))
                    ctypes.memmove(GlobalLock(handle), raw, len(raw))
                    GlobalUnlock(handle)
                    if not SetClipboardData(kind, handle):
                        GlobalFree(handle)
            finally:
                user32.CloseClipboard()
        finally:
            DestroyWindow(window)

    def get_clipboard(self):
        found = self._get(CF_UNICODETEXT)
        if not found:
            return None
        text = found[1].decode("utf-16-le", "replace").split("\0", 1)[0]
        return text.replace("\r\n", "\n")

    def set_clipboard(self, text):
        raw = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le", "replace") + b"\0\0"
        self._set({CF_UNICODETEXT: raw})

    def get_image(self):
        found = self._get(self._png_format, CF_DIB)
        if not found:
            return None
        kind, raw = found
        if kind == self._png_format:
            return raw
        out = io.BytesIO()
        try:
            Image.open(io.BytesIO(raw), formats=["DIB"]).convert("RGB").save(out, "PNG")
        except (OSError, ValueError):
            return None  # an exotic bitmap we cannot read
        return out.getvalue()

    def set_image(self, png):
        # Most programs paste the bitmap; the PNG keeps transparency for the rest.
        out = io.BytesIO()
        try:
            image = Image.open(io.BytesIO(png), formats=["PNG"]).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError):
            return
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        flat.save(out, "DIB")
        self._set({self._png_format: png, CF_DIB: out.getvalue()})


class _Shortcuts:
    def __init__(self, emit):
        self.emit, self.ready = emit, threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(2)

    def stop(self):
        PostThreadMessage(self.tid, WM_QUIT, 0, 0)
        self.thread.join(2)

    @staticmethod
    def _types_something(vk):
        """AltGr counts as Ctrl+Alt, and on many keyboards it types a character with a digit."""
        held, typed = bytearray(256), ctypes.create_unicode_buffer(8)
        held[0x11] = held[0x12] = 0x80
        return ToUnicode(vk, MapVirtualKey(vk, 0), bytes(held), typed, 8, 4, KeyboardLayout(0)) != 0

    def _run(self):
        self.tid = kernel32.GetCurrentThreadId()
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the queue
        for digit in range(10):
            if not self._types_something(0x30 + digit):
                RegisterHotKey(None, digit, 0x0001 | 0x0002 | 0x4000, 0x30 + digit)  # Alt, Ctrl, no repeat
        self.ready.set()
        while GetMessage(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self.emit(message.wParam)


class _Hooks:
    """Low-level hooks, installed only while another computer has the input."""

    def __init__(self, emit):
        self.emit = emit
        self.names = keymap.invert(keymap.WINDOWS)
        self.pressed = set()
        self.ready = threading.Event()
        self.ok = False
        self.parked = None  # where the cursor is held
        self.moved_by_hand = 0.0  # when a mouse last moved
        self.seen = dict.fromkeys(("moves", "right", "down", "programs", "away"), 0)  # for the log

    def begin(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(2)
        return self.ok

    def end(self):
        PostThreadMessage(self.tid, WM_QUIT, 0, 0)
        self.thread.join(2)
        s = self.seen
        if s["moves"] or s["programs"]:
            print(f"Mouse: {s['moves']} moves, {s['right']} right and {s['down']} down in all, "
                  f"{s['programs']} by other programs, {s['away']} while not held in place")

    def _run(self):
        self.tid = kernel32.GetCurrentThreadId()
        # Windows drops hooks that answer slowly, so this thread goes first.
        SetThreadPriority(GetCurrentThread(), 15)
        mouse_proc, key_proc = HOOKPROC(self._on_mouse), HOOKPROC(self._on_key)
        module = GetModuleHandle(None)
        hooks = [SetHook(14, mouse_proc, module, 0), SetHook(13, key_proc, module, 0)]
        self.ok = all(hooks)
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the queue
        self.ready.set()
        if self.ok:
            while GetMessage(ctypes.byref(message), None, 0, 0) > 0:
                pass
        for hook in filter(None, hooks):
            Unhook(hook)

    def _on_mouse(self, code, message, lparam):
        if code < 0:
            return CallNext(None, code, message, lparam)
        info = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
        high = ctypes.c_short(info.mouseData >> 16).value
        if message == 0x0200:
            # Blocked moves never land, so the offset from the cursor is the movement.
            here = w.POINT()
            if GetCursorPos(ctypes.byref(here)):
                dx, dy = info.pt.x - here.x, info.pt.y - here.y
                if self.parked and (here.x, here.y) != self.parked:
                    # The last movement before the hooks still landed, and Windows counts from either place. The
                    # nearer one is right: the other has the way between the two in it, a jump that nobody made.
                    self.seen["away"] += 1
                    dx, dy = min((dx, dy), (info.pt.x - self.parked[0], info.pt.y - self.parked[1]),
                                 key=lambda way: abs(way[0]) + abs(way[1]))
                self._moved(dx, dy, info.flags & 1)
        elif message == 0x020A:
            self.emit("scroll", 0, high)
        elif message == 0x020E:
            self.emit("scroll", high, 0)
        elif message in BUTTON_MESSAGES:
            name, down = BUTTON_MESSAGES[message]
            self.emit("button", name or ("back" if high == 1 else "forward"), down)
        return 1

    def _moved(self, dx, dy, by_program):
        """A program that moves the cursor along with the person would pull it to one side on the other computer."""
        now, seen = time.monotonic(), self.seen
        if by_program and now - self.moved_by_hand < 1:
            seen["programs"] += 1
            return
        if not by_program:
            self.moved_by_hand = now
        if dx or dy:
            seen["moves"] += 1
            seen["right"] += dx
            seen["down"] += dy
            self.emit("motion", dx, dy)

    def _name(self, info):
        if info.vkCode in VK_NAMES:
            return VK_NAMES[info.vkCode]
        scan = info.scanCode
        if scan > 0xFF:  # the phantom Ctrl that Windows adds to AltGr
            return None
        if scan == 0:
            scan = MapVirtualKey(info.vkCode, 4) & 0xFF
        extended = 0xE000 if info.flags & 1 else 0
        # Right Shift is flagged as extended although its code is not.
        return self.names.get(scan | extended) or self.names.get(scan)

    def _on_key(self, code, message, lparam):
        if code < 0:
            return CallNext(None, code, message, lparam)
        info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
        down = not info.flags & 0x80
        key = (info.vkCode, info.scanCode)
        if not down and key not in self.pressed:
            # Pressed before the switch: let this computer see the release.
            return CallNext(None, code, message, lparam)
        (self.pressed.add if down else self.pressed.discard)(key)
        name = self._name(info)
        if name:
            self.emit("key", name, down)
        return 1
