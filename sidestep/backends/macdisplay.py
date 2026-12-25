"""One more screen for a Mac, which another computer shows: a monitor that is not there.

macOS makes one for any app that asks, and takes it away when that app lets go of it or ends. Nothing has to be
installed for that. Apple does not describe how, but other apps have been doing it since macOS 10.14.
"""

import ctypes
import threading
import time

import objc
import Quartz as Q
from libdispatch import dispatch_get_global_queue

from ..screens import ScreenError

MAKER, KIND, NUMBER = 0x5259, 0x4242, 1  # by which macOS knows it again
PIXEL = 0.2646  # millimetres, as on a monitor of 96 pixels an inch
OPEN_LID = 12  # kPMSetClamshellSleepState, by its number in what Apple has published of macOS
AWAKE = 60  # seconds that a closed MacBook waits for the other computer to come back
_screen = None  # there for as long as this is
_power = None  # the way to the part of macOS that sends a MacBook to sleep
_later = None  # what lets it do that again


def _stay_up(on):
    """Whether this MacBook goes on with its lid closed. macOS never undoes this by itself, not even once the app is gone."""
    global _power
    if _power is None:
        kit, system = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit"), ctypes.CDLL(None)
        kit.IOServiceMatching.restype = ctypes.c_void_p
        kit.IOServiceGetMatchingService.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        kit.IOServiceOpen.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint)]
        kit.IOConnectCallScalarMethod.argtypes = [
            ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint64), ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        service, there = kit.IOServiceGetMatchingService(0, kit.IOServiceMatching(b"IOPMrootDomain")), ctypes.c_uint()
        code = kit.IOServiceOpen(service, ctypes.c_uint.in_dll(system, "mach_task_self_").value, 0, ctypes.byref(there))
        if code:
            print(f"Second screen: the lid has to stay open ({code:#x})")
        _power = kit, None if code else there.value
    kit, there = _power
    code = kit.IOConnectCallScalarMethod(there, OPEN_LID, ctypes.byref(ctypes.c_uint64(on)), 1, None, None) if there else 1
    return not code


def _keep_up():
    """For now, as the extra screen can still be seen with the lid closed."""
    global _later
    if _later:
        _later.cancel()
        _later = None
    _stay_up(True)


def let_sleep():
    """Closing the lid sends it to sleep again. If that is closed already, it does so at once."""
    global _later
    if _later:
        _later.cancel()
        _later = None
    _stay_up(False)


def installed():
    return True  # it is a part of macOS


def _parts():
    return [objc.lookUpClass("CGVirtualDisplay" + name) for name in ("", "Descriptor", "Settings", "Mode")]


def possible():
    try:
        return bool(_parts())
    except objc.nosuchclass_error:
        return False


def _active():
    _, ids, count = Q.CGGetActiveDisplayList(16, None, None)
    return list(ids[:count]) if count else []


def _place(display):
    bounds = Q.CGDisplayBounds(display)
    return int(bounds.origin.x), int(bounds.origin.y), int(bounds.size.width), int(bounds.size.height)


def area():
    """(left, top, width, height) of the extra screen on the desktop, or None while there is none."""
    screen = _screen
    if screen:
        _keep_up()  # again and again, as macOS has reasons of its own to change it
    return _place(screen.displayID()) if screen and screen.displayID() in _active() else None


def turn_on(wanted, side="right", scale=None):
    """Add it to the desktop, on that side of the main screen, in this size. Gives its place."""
    global _screen
    turn_off()
    screen, descriptor, settings, mode = _parts()
    width, height = (size // 2 * 2 for size in wanted)
    with objc.autorelease_pool():
        about = descriptor.alloc().init()
        about.setQueue_(dispatch_get_global_queue(0, 0))
        about.setName_("Rybbon")
        about.setMaxPixelsWide_(width)
        about.setMaxPixelsHigh_(height)
        about.setSizeInMillimeters_((width * PIXEL, height * PIXEL))
        about.setVendorID_(MAKER)
        about.setProductID_(KIND)
        about.setSerialNum_(NUMBER)
        made = screen.alloc().initWithDescriptor_(about)
        if made is None or not made.displayID():
            raise ScreenError("macOS did not make the extra screen.")
        how = settings.alloc().init()
        how.setHiDPI_(0)
        # The smaller ones are there to choose from in System Settings, for larger text.
        how.setModes_([mode.alloc().initWithWidth_height_refreshRate_(round(width * part) // 2 * 2, round(height * part) // 2 * 2, 60)
                       for part in (1, 5 / 6, 2 / 3)])
        if not made.applySettings_(how):
            raise ScreenError("macOS did not accept the size of the extra screen.")
        _screen = made
        display = made.displayID()
        del made
    end = time.monotonic() + 5
    while not area():
        if time.monotonic() > end:
            turn_off()
            raise ScreenError("macOS did not turn on the extra screen.")
        time.sleep(.05)
    _put(display, side)
    return area()


def _put(display, side):
    """Beside everything else on that side, and level with the main screen, which stays the main one."""
    width, height = _place(display)[2:]
    others = [_place(other) for other in _active() if other != display]
    if not others:
        return  # the lid is closed, and this is all there is
    left, top = min(p[0] for p in others), min(p[1] for p in others)
    right, bottom = max(p[0] + p[2] for p in others), max(p[1] + p[3] for p in others)
    x, y = {"left": (left - width, 0), "right": (right, 0), "up": (0, top - height), "down": (0, bottom)}[side]
    code, change = Q.CGBeginDisplayConfiguration(None)
    if code:
        return  # it stays where macOS has put it
    Q.CGConfigureDisplayMirrorOfDisplay(change, display, Q.kCGNullDirectDisplay)
    Q.CGConfigureDisplayOrigin(change, display, x, y)
    Q.CGCompleteDisplayConfiguration(change, Q.kCGConfigureForSession)


def turn_off():
    """Let go of it. macOS moves what is there to the other screens."""
    global _screen, _later
    if not _screen:
        return
    if _later:
        _later.cancel()
    _later = threading.Timer(AWAKE, let_sleep)
    _later.daemon = True
    _later.start()
    display = _screen.displayID()
    with objc.autorelease_pool():
        _screen = None
    end = time.monotonic() + 3
    while display in _active() and time.monotonic() < end:
        time.sleep(.05)
