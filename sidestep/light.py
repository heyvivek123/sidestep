"""The light that runs around the edge of the screen when the cursor crosses.

It starts where the cursor comes in, travels both ways around the screen and fades. It
is drawn once as a soft strip, tail to head, and the system then only slides that strip
along each side, which costs next to nothing and stays smooth.
"""

import sys
import threading
import time


DEPTH = 190  # how far the light reaches into the screen, in points
SECONDS = 1.7
OPPOSITE = {"left": "right", "right": "left", "up": "down", "down": "up"}
# From the head of the light to its tail: the gradients of ui/app.css, a little brighter.
COLOURS = {
    "green": ("#d8f08a", "#5fd049", "#1fae3c", "#e9b36a"),
    "ember": ("#ffb27a", "#ff5a14", "#f47a34", "#9fc0dc"),
    "pink": ("#ffb3d0", "#f52c77", "#f2649b", "#f4a3c4"),
    "amber": ("#ffe88a", "#eac11c", "#e59a45", "#b9c4c9"),
    "sunset": ("#ffc79f", "#f07a48", "#c98a86", "#5d8fb8"),
    "teal": ("#c4e8ff", "#3fb0cf", "#1f8f9c", "#7fa9d8"),
    "coral": ("#ffd0a6", "#f4544a", "#f79a58", "#a9cbe4"),
    "meadow": ("#e8f7a6", "#a4d14e", "#5fae62", "#cfe3c4"),
}


CURVE = (.25, .1, .25, 1)  # as in cubic-bezier(): sets off softly and settles slowly


def ease(t):
    """How far along CURVE is at a time from 0 to 1."""
    def at(first, second, u):
        return 3 * (1 - u) ** 2 * u * first + 3 * (1 - u) * u * u * second + u ** 3

    low, high = 0.0, 1.0
    for _ in range(18):
        middle = (low + high) / 2
        low, high = (middle, high) if at(CURVE[0], CURVE[2], middle) < t else (low, middle)
    return at(CURVE[1], CURVE[3], low)


def strength(t):
    """How bright the whole light is: there almost at once, and slow to fade."""
    if t < .12:
        return t / .12 * (2 - t / .12)
    return 1 if t < .4 else (1 - (t - .4) / .6) ** 1.5


def travel(width, height, arriving):
    """(how far the head goes, length of the tail, length of the soft head)."""
    half = width + height  # to the point opposite the start
    # Where the cursor leaves, the light only opens up around that point.
    far = half if arriving else half * .13
    return far, half * (.55 if arriving else .3), half * .06 + 40


def pieces(width, height, edge, at):
    """The sides the light passes, going both ways from a point on one of them.

    Each is (edge, first, last, passed): where on that side the light enters and leaves,
    from the left or the top, and how far it has come by then.
    """
    # Clockwise, with where each side begins and ends.
    sides = [("up", 0, width), ("right", 0, height), ("down", width, 0), ("left", height, 0)]
    start = next(i for i, side in enumerate(sides) if side[0] == edge)
    found = []
    for step in (1, -1):
        left, passed, i, first = width + height, 0, start, at
        while left > 0:
            name, a, b = sides[i % 4]
            goal = b if step > 0 else a
            length = min(left, abs(goal - first))
            if length > 0:
                found.append((name, first, first + (length if goal > first else -length), passed))
            left, passed, i = left - length, passed + length, i + step
            name, a, b = sides[i % 4]
            first = a if step > 0 else b
    return found


def strip(look, tail, head, depth, scale=1.0):
    """The light travelling right along the top edge, its colours multiplied by its alpha."""
    from PIL import Image, ImageChops  # here, to take no memory until it is needed

    size = max(2, round(tail + head)), max(2, round(depth))
    along = Image.new("L", (256, 1))
    middle = tail / (tail + head)
    for x in range(256):
        at = x / 255
        rise = max(0.0, at / middle) ** 1.7 if at < middle else (1 - (at - middle) / (1 - middle)) ** 2 * (1 + 2 * (at - middle) / (1 - middle))
        along.putpixel((x, 0), round(255 * min(1.0, rise)))
    inward = Image.new("L", (1, size[1]))
    for y in range(size[1]):
        z = y / scale
        value = .5 * 2.718 ** (-z / 5) + .72 * 2.718 ** (-z / 48)
        inward.putpixel((0, y), round(255 * min(1.0, value) * (1 - y / size[1]) ** .8))
    colours = Image.new("RGB", (4, 1))
    for x, colour in enumerate(reversed(COLOURS[look])):
        colours.putpixel((x, 0), tuple(bytes.fromhex(colour[1:])))
    smooth = Image.Resampling.BICUBIC
    alpha = ImageChops.multiply(along.resize(size, smooth), inward.resize(size, Image.Resampling.NEAREST))
    channels = [ImageChops.multiply(c, alpha) for c in colours.resize((size[0], 1), smooth).resize(size).split()]
    return Image.merge("RGBA", (*channels, alpha))


def turned(image, edge, forward):
    """The strip as it lies along a side, going right or down when forward."""
    from PIL import Image

    if not forward:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if edge in ("left", "right"):
        image = image.transpose(Image.Transpose.TRANSPOSE)
    if edge == "down":
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if edge == "right":
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return image


_few = threading.Semaphore(3)  # going back and forth quickly must not pile them up


def show(backend, edge, point, look, arriving, tell=False):
    """Light up the screen that point is on, from there along that edge. Does not wait.

    arriving: whether the cursor comes in there, or leaves. tell: note in the log how it went.
    """
    draw = {"darwin": _mac, "win32": _windows}.get(sys.platform)
    if not draw or not _few.acquire(blocking=False):
        return

    def run():
        try:
            if not backend.full_screen():  # never over a game or a video
                done = draw(edge, point, look, arriving)
                if tell:
                    print(f"Edge light: {done}")
        except Exception as e:  # only decoration
            print(f"Edge light failed: {e!r}")
        finally:
            _few.release()

    threading.Thread(target=run, daemon=True).start()


def _along(edge, point, left, top, width, height):
    """How far along that side a point of the screen is."""
    across = edge in ("up", "down")
    at, size = (point[0] - left, width) if across else (point[1] - top, height)
    return min(size - 1, max(1, at))


def _windows(edge, point, look, arriving):
    """One see-through window for each side. Only its place and brightness change."""
    import ctypes
    from ctypes import wintypes as w

    class Blend(ctypes.Structure):
        _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]

    class Header(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                    ("compression", w.DWORD), ("bytes", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("used", w.DWORD), ("important", w.DWORD)]

    class Monitor(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    # Libraries of our own, so that these types do not get in the way of other modules.
    user, gdi, dwm = (ctypes.WinDLL(name, use_last_error=True) for name in ("user32", "gdi32", "dwmapi"))
    user.CreateWindowExW.restype = w.HWND
    user.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, *[ctypes.c_void_p] * 4]
    user.MonitorFromPoint.restype = ctypes.c_void_p
    user.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
    user.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user.UpdateLayeredWindow.argtypes = [w.HWND, w.HDC, *[ctypes.c_void_p] * 2, w.HDC, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD]
    user.SetWindowPos.argtypes = [w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT]
    user.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    user.DestroyWindow.argtypes = [w.HWND]
    user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    gdi.CreateCompatibleDC.restype, gdi.CreateCompatibleDC.argtypes = w.HDC, [w.HDC]
    gdi.CreateDIBSection.restype = w.HBITMAP
    gdi.CreateDIBSection.argtypes = [w.HDC, ctypes.c_void_p, w.UINT, ctypes.c_void_p, w.HANDLE, w.DWORD]
    gdi.SelectObject.argtypes = [w.HDC, w.HANDLE]
    gdi.DeleteDC.argtypes, gdi.DeleteObject.argtypes = [w.HDC], [w.HANDLE]

    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels on every monitor
    monitor = user.MonitorFromPoint(w.POINT(int(point[0]), int(point[1])), 2)
    info = Monitor(size=ctypes.sizeof(Monitor))
    if not user.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    left, top = info.all.left, info.all.top
    width, height = info.all.right - left, info.all.bottom - top
    dpi = w.UINT(96)
    ctypes.WinDLL("shcore").GetDpiForMonitor(ctypes.c_void_p(monitor), 0, ctypes.byref(dpi), ctypes.byref(w.UINT()))
    scale = dpi.value / 96
    depth = round(DEPTH * scale)
    far, tail, head = travel(width, height, arriving)
    image = strip(look, tail, head, depth, scale)
    long = image.width
    sides = []
    frames, start = 0, 0.0
    try:
        for name, first, last, passed in pieces(width, height, edge, _along(edge, point, left, top, width, height)):
            forward = last > first
            lying = turned(image, name, forward)
            header = Header(ctypes.sizeof(Header), lying.width, -lying.height, 1, 32)
            bits = ctypes.c_void_p()
            bitmap = gdi.CreateDIBSection(None, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
            if not bitmap:
                raise MemoryError("no room for the light")
            data = lying.tobytes("raw", "BGRA")
            ctypes.memmove(bits, data, len(data))
            dc = gdi.CreateCompatibleDC(None)
            old = gdi.SelectObject(dc, bitmap)
            # Layered, clicks go through, always on top, not in the taskbar, never active.
            window = user.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x8000000, "Static", None, 0x80000000, 0, 0, 1, 1, None, None, None, None)
            sides.append((name, first, abs(last - first), passed, forward, window, dc, bitmap, old))
        message = w.MSG()
        start = time.perf_counter()
        shown = set()
        while (t := (time.perf_counter() - start) / SECONDS) < 1:
            gone, blend = far * ease(t), Blend(0, 0, round(255 * strength(t)), 1)
            for name, first, length, passed, forward, window, dc, *_ in sides:
                back = gone - passed - tail  # where the end of the tail is on this side
                low, high = max(0, round(back)), min(round(length), round(back) + long)
                if high - low < 1:
                    if window in shown:
                        user.ShowWindow(window, 0)
                        shown.discard(window)
                    continue
                place = round(first) + low if forward else round(first) - high
                inside = low - round(back) if forward else long - (high - round(back))
                if name in ("up", "down"):
                    spot = w.POINT(left + place, top if name == "up" else top + height - depth)
                    size, source = w.SIZE(high - low, depth), w.POINT(inside, 0)
                else:
                    spot = w.POINT(left if name == "left" else left + width - depth, top + place)
                    size, source = w.SIZE(depth, high - low), w.POINT(0, inside)
                if not user.UpdateLayeredWindow(window, None, ctypes.byref(spot), ctypes.byref(size), dc,
                                                ctypes.byref(source), 0, ctypes.byref(blend), 2):
                    raise ctypes.WinError(ctypes.get_last_error())
                if window not in shown:
                    shown.add(window)
                    user.SetWindowPos(window, w.HWND(-1), 0, 0, 0, 0, 0x53)  # on top, without taking focus
            while user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user.DispatchMessageW(ctypes.byref(message))
            frames += 1
            before = time.perf_counter()
            dwm.DwmFlush()  # until the screen has been drawn
            if time.perf_counter() - before < .002:
                time.sleep(.012)
    finally:
        for *_, window, dc, bitmap, old in sides:
            user.DestroyWindow(window)
            gdi.SelectObject(dc, old)
            gdi.DeleteDC(dc)
            gdi.DeleteObject(bitmap)
    return f"{frames} pictures in {time.perf_counter() - start:.2f} s on {width} x {height}"


_panels = []


def _mac(edge, point, look, arriving):
    """Core Animation moves the strips, so nothing is left to do here while they run."""
    import Quartz as Q
    from PyObjCTools import AppHelper

    _, ids, count = Q.CGGetDisplaysWithPoint(Q.CGPointMake(*point), 1, None, None)
    bounds = Q.CGDisplayBounds(ids[0] if count else Q.CGMainDisplayID())
    left, top, width, height = bounds.origin.x, bounds.origin.y, bounds.size.width, bounds.size.height
    primary = Q.CGDisplayBounds(Q.CGMainDisplayID()).size.height
    far, tail, head = travel(width, height, arriving)
    # Soft along its way, so a quarter of the detail will do there.
    image = strip(look, tail / 4, head / 4, DEPTH * 2, 2)
    space = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)
    sides = []
    for name, first, last, passed in pieces(width, height, edge, _along(edge, point, left, top, width, height)):
        lying = turned(image, name, last > first)
        picture = Q.CGImageCreate(
            lying.width, lying.height, 8, 32, lying.width * 4, space, Q.kCGImageAlphaPremultipliedLast,
            Q.CGDataProviderCreateWithCFData(lying.tobytes()), None, True, Q.kCGRenderingIntentDefault)
        sides.append((name, first, abs(last - first), passed, last > first, picture))
    shown = threading.Event()
    problem = []

    def build():
        try:
            _panels.append(_mac_panel((left, primary - top - height, width, height), sides, far, tail, head))
            AppHelper.callLater(SECONDS + .1, lambda: _panels.pop(0).close())
        except Exception as e:
            problem.append(e)
        shown.set()

    AppHelper.callAfter(build)
    if not shown.wait(5):
        return "no window system"
    if problem:
        raise problem[0]
    time.sleep(SECONDS)
    return f"{len(sides)} sides on {width:.0f} x {height:.0f}"


def _mac_panel(frame, sides, far, tail, head):
    import AppKit
    import Quartz as Q

    left, bottom, width, height = frame
    panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        AppKit.NSMakeRect(left, bottom, width, height),
        AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel, AppKit.NSBackingStoreBuffered, False)
    panel.setReleasedWhenClosed_(False)
    panel.setLevel_(AppKit.NSPopUpMenuWindowLevel)
    panel.setHidesOnDeactivate_(False)
    panel.setIgnoresMouseEvents_(True)
    panel.setOpaque_(False)
    panel.setHasShadow_(False)
    panel.setBackgroundColor_(AppKit.NSColor.clearColor())
    panel.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorStationary
                                 | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
    view = panel.contentView()
    view.setWantsLayer_(True)
    whole = Q.CALayer.layer()
    whole.setFrame_(AppKit.NSMakeRect(0, 0, width, height))
    long = tail + head
    for name, first, length, passed, forward, picture in sides:
        low = first if forward else first - length
        across = name in ("up", "down")
        side, light = Q.CALayer.layer(), Q.CALayer.layer()
        if across:
            side.setFrame_(AppKit.NSMakeRect(low, height - DEPTH if name == "up" else 0, length, DEPTH))
            light.setBounds_(AppKit.NSMakeRect(0, 0, long, DEPTH))
        else:  # these layers count from the bottom up
            side.setFrame_(AppKit.NSMakeRect(0 if name == "left" else width - DEPTH, height - low - length, DEPTH, length))
            light.setBounds_(AppKit.NSMakeRect(0, 0, DEPTH, long))
        side.setMasksToBounds_(True)
        light.setAnchorPoint_(AppKit.NSMakePoint(0, 0))
        light.setContents_(picture)

        def at(gone):
            back = gone - passed - tail
            return back if forward == across else length - back - long

        light.setPosition_(AppKit.NSMakePoint(at(far), 0) if across else AppKit.NSMakePoint(0, at(far)))
        move = Q.CABasicAnimation.animationWithKeyPath_("position.x" if across else "position.y")
        move.setFromValue_(at(0))
        move.setToValue_(at(far))
        move.setDuration_(SECONDS)
        move.setTimingFunction_(Q.CAMediaTimingFunction.functionWithControlPoints____(*CURVE))
        light.addAnimation_forKey_(move, "move")
        side.addSublayer_(light)
        whole.addSublayer_(side)
    fade = Q.CAKeyframeAnimation.animationWithKeyPath_("opacity")
    times = [n / 25 for n in range(26)]
    fade.setKeyTimes_(times)
    fade.setValues_([strength(t) for t in times])
    fade.setDuration_(SECONDS)
    whole.setOpacity_(0)
    whole.addAnimation_forKey_(fade, "fade")
    view.layer().addSublayer_(whole)
    panel.orderFrontRegardless()
    return panel
