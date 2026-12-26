import ctypes
import functools
import os
import re
import subprocess
import sys
import threading
import time

import objc
import Quartz as Q
from AppKit import (
    NSEvent,
    NSEventMaskKeyDown,
    NSBitmapImageFileTypePNG,
    NSBitmapImageRep,
    NSPasteboard,
    NSPasteboardTypeFileURL,
    NSPasteboardTypePNG,
    NSPasteboardTypeString,
    NSPasteboardTypeTIFF,
)
from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
from Foundation import (
    NSActivityLatencyCritical,
    NSActivityUserInitiatedAllowingIdleSystemSleep,
    NSData,
    NSProcessInfo,
)

from PyObjCTools import AppHelper

from .. import keymap

# PyObjC looks a name up when it is first used, which fails when two threads do that at once, as with these.
Q.CGColorSpaceCreateWithName, Q.kCGColorSpaceSRGB

# name -> (generic flag, left/right specific bit)
MODIFIERS = {
    "ControlLeft": (Q.kCGEventFlagMaskControl, 0x1),
    "ShiftLeft": (Q.kCGEventFlagMaskShift, 0x2),
    "ShiftRight": (Q.kCGEventFlagMaskShift, 0x4),
    "MetaLeft": (Q.kCGEventFlagMaskCommand, 0x8),
    "MetaRight": (Q.kCGEventFlagMaskCommand, 0x10),
    "AltLeft": (Q.kCGEventFlagMaskAlternate, 0x20),
    "AltRight": (Q.kCGEventFlagMaskAlternate, 0x40),
    "ControlRight": (Q.kCGEventFlagMaskControl, 0x2000),
}
BUTTON_NUMBERS = {"left": 0, "right": 1, "middle": 2, "back": 3, "forward": 4}
BUTTON_NAMES = {number: name for name, number in BUTTON_NUMBERS.items()}
DOWN = {Q.kCGEventLeftMouseDown, Q.kCGEventRightMouseDown, Q.kCGEventOtherMouseDown}
UP = {Q.kCGEventLeftMouseUp, Q.kCGEventRightMouseUp, Q.kCGEventOtherMouseUp}
MOVES = {Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDragged,
         Q.kCGEventRightMouseDragged, Q.kCGEventOtherMouseDragged}
PIXELS_PER_NOTCH = 40
CONCEALED = "org.nspasteboard.ConcealedType"


def _version():
    return tuple(NSProcessInfo.processInfo().operatingSystemVersion())[:2]


def permission_name(version):
    """What System Settings calls the list of apps that may move the mouse."""
    if version >= (27, 3):
        return "System & App Protection Override"
    return "Device Control and Data Access" if version >= (27, 0) else "Accessibility"


def _tidy(kind):
    """Let go of what macOS made during each call. On threads that never end, it would keep all of it."""
    def tidied(method):
        @functools.wraps(method)
        def call(*args, **more):
            with objc.autorelease_pool():
                return method(*args, **more)
        return call

    for name, method in list(vars(kind).items()):
        if callable(method):
            setattr(kind, name, tidied(method))
    return kind


@_tidy
class MacBackend:
    os_name = "macos"
    autorepeats = False

    def __init__(self):
        self._tap = None
        self._looked = 0.0  # when it was last checked that we still have the input
        self._awake = None
        self._held_buttons = []
        self._held_mods = set()
        self._screen = (0, 0, 0, 0)
        self._position = self.cursor()
        self._click = (None, 0.0, (0, 0), 0)
        # Without this, macOS slows the app down (App Nap) once its window is
        # closed, and the cursor stutters. The computer may still go to sleep.
        self._activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            NSActivityUserInitiatedAllowingIdleSystemSleep | NSActivityLatencyCritical,
            "Sharing the mouse and keyboard")
        # Asks for permission and adds the app to the list in System Settings.
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})

    def problem(self):
        if AXIsProcessTrusted():
            return None
        app = "Rybbon" if getattr(sys, "frozen", False) else "the app you started Rybbon from"
        return (
            f"macOS is blocking the mouse and keyboard. Switch on {app} under {permission_name(_version())}. "
            "If it is not there, add it with the + button."
        )

    def fix_problem(self):
        if getattr(sys, "frozen", False) and not AXIsProcessTrusted():
            # After an update, the switch can be on and still belong to the version before. Take only our own
            # entries off the list, then ask again. PostEvent has no switch of its own but is asked for separately.
            for service in ("Accessibility", "PostEvent"):
                subprocess.run(["tccutil", "reset", service, "com.sidestep.app"], capture_output=True)
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])

    def screens(self):
        """Each as (left, top, width, height), the main one first."""
        _, ids, count = Q.CGGetActiveDisplayList(16, None, None)
        return [(int(r.origin.x), int(r.origin.y), int(r.size.width), int(r.size.height)) for r in map(Q.CGDisplayBounds, ids[:count])]

    def extra_screen(self):
        from . import macdisplay
        return macdisplay if macdisplay.possible() else None

    def screen(self):
        _, ids, count = Q.CGGetActiveDisplayList(16, None, None)
        if not count:  # the displays are asleep
            return self._screen
        rects = [Q.CGDisplayBounds(i) for i in ids[:count]]
        left = min(r.origin.x for r in rects)
        top = min(r.origin.y for r in rects)
        right = max(r.origin.x + r.size.width for r in rects)
        bottom = max(r.origin.y + r.size.height for r in rects)
        self._screen = (int(left), int(top), int(right - left), int(bottom - top))
        return self._screen

    def cursor(self):
        p = Q.CGEventGetLocation(Q.CGEventCreate(None))
        return (p.x, p.y)

    def buttons_down(self):
        state = Q.kCGEventSourceStateCombinedSessionState
        return any(Q.CGEventSourceButtonState(state, b) for b in (0, 1, 2))

    def warp(self, x, y):
        Q.CGWarpMouseCursorPosition((x, y))
        self._position = (x, y)
        if not self._tap:
            Q.CGAssociateMouseAndMouseCursorPosition(True)  # or macOS ignores the mouse for the next quarter of a second

    def grab(self, emit):
        tap = _Tap(emit)
        if not tap.begin():
            return False
        Q.CGAssociateMouseAndMouseCursorPosition(False)
        self._tap = tap
        return True

    def ungrab(self):
        if self._tap:
            self._tap.end()
            self._tap = None
            Q.CGAssociateMouseAndMouseCursorPosition(True)

    def still_grabbed(self):
        """Not on the lock screen, where the person needs the mouse and keyboard here, nor when macOS has ended the tap."""
        now = time.monotonic()
        if now - self._looked < 0.5:
            return True
        self._looked = now
        return self._tap.alive() and not self.locked()

    def _flags(self):
        flags = 0
        for name in self._held_mods:
            generic, specific = MODIFIERS[name]
            flags |= generic | specific
        return flags

    def _post_mouse(self, kind, button, clicks=0):
        event = Q.CGEventCreateMouseEvent(None, kind, self._position, button)
        Q.CGEventSetFlags(event, self._flags())
        if clicks:
            Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, clicks)
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def move(self, x, y):
        self._position = (x, y)
        if self._held_buttons:
            button = self._held_buttons[0]
            kind = {0: Q.kCGEventLeftMouseDragged, 1: Q.kCGEventRightMouseDragged}.get(
                button, Q.kCGEventOtherMouseDragged)
            self._post_mouse(kind, button)
        else:
            self._post_mouse(Q.kCGEventMouseMoved, 0)

    def button(self, name, down):
        number = BUTTON_NUMBERS[name]
        if down:
            self._held_buttons.append(number)
            # macOS does not count double clicks for synthetic events.
            last, when, where, count = self._click
            now = time.monotonic()
            near = max(abs(a - b) for a, b in zip(where, self._position)) < 5
            count = count + 1 if last == number and near and now - when < 0.5 else 1
            self._click = (number, now, self._position, count)
        elif number in self._held_buttons:
            self._held_buttons.remove(number)
        kinds = {
            0: (Q.kCGEventLeftMouseUp, Q.kCGEventLeftMouseDown),
            1: (Q.kCGEventRightMouseUp, Q.kCGEventRightMouseDown),
        }.get(number, (Q.kCGEventOtherMouseUp, Q.kCGEventOtherMouseDown))
        self._post_mouse(kinds[down], number, self._click[3])

    def scroll(self, dx, dy):
        event = Q.CGEventCreateScrollWheelEvent(
            None, Q.kCGScrollEventUnitPixel, 2,
            round(dy * PIXELS_PER_NOTCH / 120), round(-dx * PIXELS_PER_NOTCH / 120))
        Q.CGEventSetFlags(event, self._flags())
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def key(self, name, down):
        if name not in keymap.MAC:
            return
        if name in MODIFIERS:
            (self._held_mods.add if down else self._held_mods.discard)(name)
        event = Q.CGEventCreateKeyboardEvent(None, keymap.MAC[name], down)
        # Arrow and function keys carry marker flags of their own; keep those.
        marks = Q.CGEventGetFlags(event) & (
            Q.kCGEventFlagMaskNumericPad | Q.kCGEventFlagMaskSecondaryFn)
        Q.CGEventSetFlags(event, marks | self._flags())
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def keep_awake(self, on):
        if self._awake:
            self._awake.terminate()
            self._awake.wait()
        # Ends by itself if this program does.
        self._awake = subprocess.Popen(["caffeinate", "-di", "-w", str(os.getpid())]) if on else None

    def battery(self):
        try:
            text = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        found = re.search(r"(\d+)%", text)
        return {"percent": int(found[1]), "charging": "AC Power" in text} if found else None

    def camera(self, width, near, video=()):
        from .macscreen import Camera  # only when wanted: it takes memory
        return Camera(width, near, video)

    def webcams(self):
        from .macwebcam import names
        return names()

    def webcam(self, name):
        from .macwebcam import Webcam
        return Webcam(name)

    def forget_camera(self):
        pass  # there is none for other programs on a Mac

    def full_screen(self):
        windows = Q.CGWindowListCopyWindowInfo(
            Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or ()
        bounds = [(w["kCGWindowLayer"], w["kCGWindowBounds"]) for w in windows]
        if any(layer == 24 for layer, _ in bounds):  # the menu bar
            return False
        front = next((b for layer, b in bounds if layer == 0), None)
        _, ids, count = Q.CGGetActiveDisplayList(16, None, None)
        return bool(front) and any(  # beside a camera notch, the window starts below it
            front["X"] == d.origin.x and front["Width"] == d.size.width
            and front["Y"] + front["Height"] == d.origin.y + d.size.height
            for d in map(Q.CGDisplayBounds, ids[:count]))

    def locked(self):
        return bool((Q.CGSessionCopyCurrentDictionary() or {}).get("CGSSessionScreenIsLocked"))

    def lock(self):
        ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login").SACLockScreenImmediate()

    def watch_shortcuts(self, emit):
        digits = {keymap.MAC[f"Digit{n}"]: n for n in range(10)}
        wanted = Q.kCGEventFlagMaskControl | Q.kCGEventFlagMaskAlternate
        others = Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskShift
        monitors = []

        def pressed(event):
            if event.modifierFlags() & (wanted | others) == wanted and event.keyCode() in digits and not event.isARepeat():
                emit(digits[event.keyCode()])
            return event

        def begin():  # one for other programs, one for our own window
            monitors.extend((
                NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown, lambda e: pressed(e) and None),
                NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown, pressed)))

        def end():
            while monitors:
                NSEvent.removeMonitor_(monitors.pop())

        AppHelper.callAfter(begin)
        return lambda: AppHelper.callAfter(end)

    def clipboard_token(self):
        return NSPasteboard.generalPasteboard().changeCount()

    def clipboard_is_secret(self):
        return CONCEALED in (NSPasteboard.generalPasteboard().types() or [])

    def get_clipboard(self):
        text = NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
        return None if text is None else str(text)

    def set_clipboard(self, text):
        board = NSPasteboard.generalPasteboard()
        board.clearContents()
        board.setString_forType_(text, NSPasteboardTypeString)

    def get_image(self):
        board = NSPasteboard.generalPasteboard()
        if NSPasteboardTypeFileURL in (board.types() or []):
            return None  # a copied file, whose only picture is its icon
        data = board.dataForType_(NSPasteboardTypePNG)
        if data is None:
            tiff = board.dataForType_(NSPasteboardTypeTIFF)
            picture = tiff and NSBitmapImageRep.imageRepWithData_(tiff)
            data = picture and picture.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
        return bytes(data) if data else None

    def set_image(self, png):
        board = NSPasteboard.generalPasteboard()
        board.clearContents()
        board.setData_forType_(NSData.dataWithBytes_length_(png, len(png)), NSPasteboardTypePNG)


class _Tap:
    """An event tap, active only while another computer has the input."""

    def __init__(self, emit):
        self.emit = emit
        self.names = keymap.invert(keymap.MAC)
        self.pressed = set()
        self.ready = threading.Event()
        self.ok = False

    def begin(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(2)
        return self.ok

    def alive(self):
        """macOS switches it off now and then, and for good when it takes the permission away."""
        if not Q.CGEventTapIsEnabled(self.tap):
            Q.CGEventTapEnable(self.tap, True)
        return Q.CGEventTapIsEnabled(self.tap)

    def end(self):
        Q.CFRunLoopStop(self.loop)
        self.thread.join(2)

    def _run(self):
        kinds = DOWN | UP | MOVES | {
            Q.kCGEventKeyDown, Q.kCGEventKeyUp, Q.kCGEventFlagsChanged, Q.kCGEventScrollWheel}
        mask = 0
        for kind in kinds:
            mask |= Q.CGEventMaskBit(kind)
        self.tap = Q.CGEventTapCreate(
            Q.kCGHIDEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionDefault,
            mask, self._on_event, None)
        self.loop = Q.CFRunLoopGetCurrent()
        if self.tap is None:
            self.ready.set()
            return
        source = Q.CFMachPortCreateRunLoopSource(None, self.tap, 0)
        Q.CFRunLoopAddSource(self.loop, source, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(self.tap, True)
        self.ok = True
        self.ready.set()
        Q.CFRunLoopRun()
        Q.CGEventTapEnable(self.tap, False)
        Q.CFMachPortInvalidate(self.tap)

    def _on_event(self, proxy, kind, event, refcon):
        def field(name):
            return Q.CGEventGetIntegerValueField(event, name)

        if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
            Q.CGEventTapEnable(self.tap, True)
            return event
        if kind in MOVES:
            dx, dy = field(Q.kCGMouseEventDeltaX), field(Q.kCGMouseEventDeltaY)
            if dx or dy:
                self.emit("motion", dx, dy)
        elif kind in DOWN or kind in UP:
            name = BUTTON_NAMES.get(field(Q.kCGMouseEventButtonNumber))
            if name:
                self.emit("button", name, kind in DOWN)
        elif kind == Q.kCGEventScrollWheel:
            if field(Q.kCGScrollWheelEventIsContinuous):
                scale = 120 / PIXELS_PER_NOTCH
                dy = field(Q.kCGScrollWheelEventPointDeltaAxis1) * scale
                dx = field(Q.kCGScrollWheelEventPointDeltaAxis2) * scale
            else:
                dy = field(Q.kCGScrollWheelEventDeltaAxis1) * 120
                dx = field(Q.kCGScrollWheelEventDeltaAxis2) * 120
            if dx or dy:
                self.emit("scroll", -dx, dy)
        else:
            return self._on_key(kind, event, field(Q.kCGKeyboardEventKeycode))
        return None

    def _on_key(self, kind, event, code):
        name = self.names.get(code)
        if name == "CapsLock":  # reported once per toggle, not as press and release
            self.emit("key", name, True)
            self.emit("key", name, False)
            return None
        if kind == Q.kCGEventFlagsChanged:
            if name not in MODIFIERS:
                return event
            down = bool(Q.CGEventGetFlags(event) & MODIFIERS[name][1])
        else:
            down = kind == Q.kCGEventKeyDown
        if not down and code not in self.pressed:
            # Pressed before the switch: let this computer see the release.
            return event
        (self.pressed.add if down else self.pressed.discard)(code)
        if name:
            self.emit("key", name, down)
        return None
