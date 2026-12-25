"""Pictures of a Windows screen, from Desktop Duplication. It hands one over only when something changed.

Where that does not work, such as on a turned monitor, the desktop is copied instead. That takes longer, but always works.
"""

import ctypes
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, wait
from ctypes import wintypes as w

from PIL import Image

from ..screens import ScreenError, shrink
from ..video import RATE, REPEATS, allowed
from .com import Com, Failed, P, guid, library

TIMEOUT, LOST = 0x887A0027, 0x887A0026
FACTORY = "770aae78-f26f-4dba-a829-253c83d1b387"
# How to make video, the best first: the format, whether the graphics chip makes it, and whether it also gets the picture ready.
WAYS = ("hevc", True, True), ("h264", True, True), ("hevc", True, False), ("h264", True, False), ("h264", False, False)
FOR_A_MOMENT = 0x80070005, 0x80070057  # what Desktop Duplication says when it may work again soon
OLD = .06  # seconds after which a copy of the desktop is of no use any more
LOOKS, STILL = .012, .05  # seconds between looks at a desktop, and at one that has not changed for a while
MULTITHREAD = "9b7e4e00-342c-4106-a19f-4f2704f689f0"
TRIED = 60  # pictures after which it is known how quick a way is
ENOUGH, SLOW = .02, .025  # seconds for a picture: that keep up, and where any other way is worth a try
ENDURED = 3  # failures of a way that has worked
# By graphics chip, as a PC can have two, and each of its screens belongs to one of them.
_failed = Counter()
_paces = {}  # by size as well: seconds for a picture
OUTPUT = "00cddea8-939b-4b83-a340-a685226666cc"
TEXTURE = "6f15aaf2-d208-4e89-9ab4-489535d34f9c"


class _OutputDesc(ctypes.Structure):
    _fields_ = [("name", w.WCHAR * 32), ("area", w.RECT), ("attached", w.BOOL), ("rotation", w.UINT), ("monitor", w.HMONITOR)]


class _AdapterDesc(ctypes.Structure):
    _fields_ = [("name", w.WCHAR * 128), ("about", w.UINT * 4), ("memory", ctypes.c_size_t * 3), ("number", ctypes.c_byte * 8)]


class _TextureDesc(ctypes.Structure):
    _fields_ = [(name, w.UINT) for name in (
        "width", "height", "mips", "array", "format", "samples", "quality", "usage", "bind", "cpu", "misc")]


class _Frame(ctypes.Structure):
    _fields_ = [("presented", ctypes.c_int64), ("moved", ctypes.c_int64), ("count", w.UINT), ("rects", w.BOOL), ("masked", w.BOOL),
                ("at", w.POINT), ("visible", w.BOOL), ("metadata", w.UINT), ("shape", w.UINT)]


class _Mapped(ctypes.Structure):
    _fields_ = [("data", P), ("pitch", w.UINT), ("depth", w.UINT)]


class _Pictures:
    """A part of the desktop, of which grab() gets the newest picture and read() hands it out."""
    texture = None  # a copy on the graphics chip, where there is one

    def picture(self, width):
        def shrunk(address, pitch):
            data = (ctypes.c_ubyte * (pitch * self.size[1])).from_address(address)
            return shrink(Image.frombuffer("RGBX", self.size, data, "raw", "RGBX", pitch, 1), width)
        return self.read(shrunk)


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD), ("rest", w.DWORD * 6)]


def _compare(one, other, size):
    """Whether two pieces of memory are different."""
    memcmp = library("msvcrt").memcmp
    memcmp.argtypes = [P, P, ctypes.c_size_t]
    return memcmp(one, other, size) != 0


class _Copies(_Pictures):
    """The way that always works. It has to look for changes by itself."""
    chip = "no graphics chip, as the desktop is copied", b""

    def __init__(self, area):
        self.left, self.top, *self.size = area
        self.size = tuple(self.size)
        self._bytes = self.size[0] * self.size[1] * 4
        self._maps, self._first, self._next, self._still = [], True, 0.0, 0
        self._beside, self._looking, self._looked = ThreadPoolExecutor(1), None, 0.0
        about = _BitmapInfo(ctypes.sizeof(_BitmapInfo), self.size[0], -self.size[1], 1, 32)
        gdi = library("gdi32")
        gdi.CreateDIBSection.restype = P
        gdi.CreateDIBSection.argtypes = [P, P, w.UINT, P, P, w.DWORD]
        for _ in range(2):  # the newest, and one to compare it with
            address = P()
            bitmap = gdi.CreateDIBSection(None, ctypes.byref(about), 0, ctypes.byref(address), None, 0)
            if not bitmap:
                self.close()
                raise Failed("room for a copy", 0)
            self._maps.append((bitmap, address.value))

    def _copy(self, bitmap):
        user, gdi = library("user32"), library("gdi32")
        user.GetDC.restype, user.GetDC.argtypes = P, [P]
        user.ReleaseDC.argtypes = [P, P]
        gdi.CreateCompatibleDC.restype, gdi.CreateCompatibleDC.argtypes = P, [P]
        gdi.SelectObject.restype, gdi.SelectObject.argtypes = P, [P, P]
        gdi.BitBlt.argtypes = [P, *[ctypes.c_int] * 4, P, ctypes.c_int, ctypes.c_int, w.DWORD]
        gdi.DeleteDC.argtypes = [P]
        desktop = user.GetDC(None)
        to = gdi.CreateCompatibleDC(desktop)
        before = gdi.SelectObject(to, bitmap)
        done = gdi.BitBlt(to, 0, 0, *self.size, desktop, self.left, self.top, 0x00CC0020)
        gdi.GdiFlush()
        gdi.SelectObject(to, before)
        gdi.DeleteDC(to)
        user.ReleaseDC(None, desktop)
        if not done:
            raise Failed("copying the desktop", 0)  # as while Windows shows the lock screen

    def _look(self):
        """Copy it once more, and say whether something changed. Runs beside the rest, as copying takes long."""
        time.sleep(max(0, self._next - time.monotonic()))
        self._looked = time.monotonic()
        self._copy(self._maps[1][0])
        changed = self._first or _compare(self._maps[0][1], self._maps[1][1], self._bytes)
        self._still = 0 if changed else self._still + 1
        self._next = self._looked + (STILL if self._still > RATE / 2 else LOOKS)
        return changed

    def grab(self, timeout):
        end = time.monotonic() + timeout
        while True:
            self._looking = self._looking or self._beside.submit(self._look)
            if not wait([self._looking], max(0, end - time.monotonic())).done:
                return False
            looking, self._looking = self._looking, None
            # One that has been waiting for long is out of date.
            if looking.result() and time.monotonic() - self._looked < OLD:
                self._maps.reverse()
                self._first = False
                self._looking = self._beside.submit(self._look)  # the next, while this one is made into video
                return True

    def read(self, use):
        return use(self._maps[0][1], self.size[0] * 4)

    def close(self):
        self._beside.shutdown()  # once it has finished
        gdi = library("gdi32")
        gdi.DeleteObject.argtypes = [P]
        while self._maps:
            gdi.DeleteObject(self._maps.pop()[0])


class _Duplication(_Pictures):
    def __init__(self, area):
        self._held = []
        try:
            self._open(area)
        except BaseException:
            self.close()
            raise

    def _hold(self, thing):
        self._held.append(thing)
        return thing

    def _open(self, area):
        found = P()
        code = library("dxgi").CreateDXGIFactory1(ctypes.byref(guid(FACTORY)), ctypes.byref(found))
        if code < 0:
            raise Failed("factory", code)
        factory = self._hold(Com(found))
        adapter, output = self._find(factory, area)
        about = _AdapterDesc()
        adapter.call(8, ctypes.byref(about))
        self.chip = about.name, bytes(about.number)
        device, context = P(), P()
        for flags in (0x820, 0x20):  # for video, where it can do that
            code = library("d3d11").D3D11CreateDevice(
                adapter.pointer, 0, None, flags, None, 0, 7, ctypes.byref(device), None, ctypes.byref(context))
            if code >= 0:
                break
        if code < 0:
            raise Failed("device", code)
        self.context, self.device = self._hold(Com(context)), self._hold(Com(device))
        self.source = self._hold(self._hold(output.cast(OUTPUT)).get(22, self.device.pointer))
        size = _TextureDesc(area[2], area[3], 1, 1, 87, 1, 0, 3, 0, 0x20000, 0)  # for the processor to read
        self.copy = self._hold(self.device.get(5, ctypes.byref(size), None))
        self.size = area[2], area[3]

    def _find(self, factory, area):
        """The graphics card and output that this part of the desktop is shown by."""
        for i in range(16):
            try:
                adapter = self._hold(factory.get(12, w.UINT(i)))
            except Failed:
                break
            for j in range(16):
                try:
                    output = self._hold(adapter.get(7, w.UINT(j)))
                except Failed:
                    break
                about = _OutputDesc()
                output.call(7, ctypes.byref(about))
                r = about.area
                if about.attached and (r.left, r.top, r.right - r.left, r.bottom - r.top) == area:
                    if about.rotation > 1:
                        raise OSError("a turned monitor")
                    return adapter, output
        raise OSError("no such output")

    def on_chip(self):
        """Keep a copy of each picture on the graphics chip, for it to work with. Gives the device and that copy."""
        if not self.texture:
            self._hold(self.device.cast(MULTITHREAD)).call(5, w.BOOL(True))  # the encoder has threads of its own
            size = _TextureDesc(*self.size, 1, 1, 87, 1, 0, 0, 0x28, 0, 0)
            self.texture = self._hold(self.device.get(5, ctypes.byref(size), None))
            self.context.call(47, self.texture.pointer, self.copy.pointer, returns=None)
        return self.device, self.texture

    def grab(self, timeout):
        """Get the newest picture for read(). False when nothing changes in this time. With 0 it does not wait at all."""
        end, left = time.monotonic() + timeout, timeout
        while left >= 0:
            frame, resource = _Frame(), P()
            code = self.source.call(8, w.UINT(timeout and max(1, int(left * 1000))), ctypes.byref(frame), ctypes.byref(resource))
            if code & 0xFFFFFFFF == TIMEOUT:
                return False
            if code < 0:
                raise Failed("next picture", code)
            changed = frame.presented != 0  # otherwise only the cursor has moved
            resource = Com(resource)
            try:
                if changed:
                    texture = resource.cast(TEXTURE)
                    self.context.call(47, (self.texture or self.copy).pointer, texture.pointer, returns=None)
                    texture.free()
            finally:
                resource.free()
                self.source.call(14)
            if changed:
                return True
            left = end - time.monotonic()
        return False

    def read(self, use):
        """What use(address, bytes in a line) makes of the picture."""
        mapped = _Mapped()
        code = self.context.call(14, self.copy.pointer, w.UINT(0), w.UINT(1), w.UINT(0), ctypes.byref(mapped))
        if code < 0:
            raise Failed("reading", code)
        try:
            return use(mapped.data, mapped.pitch)
        finally:
            self.context.call(15, self.copy.pointer, w.UINT(0), returns=None)

    def close(self):
        while self._held:
            self._held.pop().free()


class Camera:
    def __init__(self, width, near, video=()):
        self.width, self.area = width, _monitor(near or (0, 0))
        self._encoder, self._due, self._again = None, 0.0, 0
        self._video, self._ways, self._way = video, [], None
        self._maker = self._making = self._next = None  # what makes the video, what it is at, and what comes after that
        self._took = []  # seconds to fetch and to make each picture, until that is judged
        self.key = False  # whether the next picture has to stand by itself
        self.bits = None  # that a video may take a second, if it is to be fewer than usual
        self._from = None  # where the pictures come from
        self._why, self._soon, self._tried = "", False, 0.0  # what keeps it from the quick way, whether that may pass, and the last try
        self._said = None  # what went wrong last, to say it once
        self._start()

    def _start(self):
        self._tried = time.monotonic()
        try:
            self._from, self._why = _Duplication(self.area), ""
        except OSError as e:
            # Not allowed for a moment while Windows shows the lock screen or asks for an administrator, and
            # not possible while another part of this app has it, for one more computer that looks.
            self._soon = getattr(e, "code", None) in FOR_A_MOMENT
            if str(e) != self._why:
                print(f"Screen: the slower way is used ({e})")
            self._why = str(e)
            self._from = _Copies(self.area)
        self._ways = [way for way in WAYS if way[0] in self._video and _failed[self._from.chip, way] < ENDURED and not (self._why and way[2])]

    def _again_quick(self):
        """Back to the quick way, if that works by now."""
        self._tried = time.monotonic()
        try:
            _Duplication(self.area).close()
        except OSError:
            return
        self._start_over()

    def take(self, timeout):
        """The newest picture, or None when nothing changes in this time: JPEG, or packets of video if that was asked for."""
        try:
            if not self._from:
                self._start()
            elif self._why and self._soon and time.monotonic() - self._tried > 1:
                self._again_quick()
            if self._ways:
                return self._film(timeout)
            return self._from.picture(self.width) if self._from.grab(timeout) else None
        except Failed as e:
            if e.code != LOST and str(e) != self._said:
                self._said = str(e)
                print(f"Screen: {e}")
            self._end_film()
            if self._from:
                self._from.close()
                self._from = None
            time.sleep(min(timeout, .1))
            return None

    def _film(self, timeout):
        """While one picture is made into video, the next one is fetched already, as both take their time."""
        end = time.monotonic() + timeout
        while True:
            packets = None
            try:
                if self._making and (self._next or self._making.done()):
                    making, self._making = self._making, None
                    packets = making.result()
                if self._next and not self._making:
                    self._making, self._next = self._maker.submit(self._make, *self._next), None
                if packets:
                    if len(self._took) >= TRIED:
                        self._judge()
                    return packets
            except OSError as e:
                return self._give_up(e)
            now = time.monotonic()
            if now >= end:
                return None
            early = self._due - now
            if self._making:
                # Waiting for a picture would keep the graphics chip from what it is at, so only a glance now and then.
                time.sleep(max(.0005, min(early, .001)))
                new = early <= 0 and not self._making.done() and self._from.grab(0)
            elif early > 0:
                time.sleep(min(early, end - now))
                continue
            else:
                new = self._from.grab(min(end - now, .05) if self._again or self.key else end - now)
            if new or self._encoder and not self._making and (self._again or self.key):
                self._due = max(self._due, time.monotonic() - 2 / RATE) + 1 / RATE
                try:
                    self._fetch(new)
                except OSError as e:
                    return self._give_up(e)

    def _fetch(self, new):
        """Get a picture ready: the new one, or else the last one again."""
        begun = time.perf_counter()
        if not self._encoder:
            from .winvideo import Encoder
            self._way = codec, chip, all_on_chip = self._best()
            self._encoder = Encoder(self._from.size, self.width, codec, chip, self._from.on_chip() if all_on_chip else None, self._from.chip[1])
            self._maker = self._maker or ThreadPoolExecutor(1)
            if self._why:
                self._encoder.how += f", the slower way ({self._why})"
            print(f"Screen: video of {self._encoder.size[0]} x {self._encoder.size[1]} by {self._encoder.how}, on {self._from.chip[0]}")
        if new:
            self._again = REPEATS
            picture = self._encoder.fetch_texture() if self._from.texture else self._from.read(self._encoder.fetch)
        else:
            self._again -= self._again > 0
            picture = self._encoder.last()
        if picture:
            key, self.key = self.key, False
            self._next = picture, key, allowed(self.bits, self._encoder.size, self._again), begun, time.perf_counter() - begun if new else None

    def _make(self, picture, key, bits, begun, fetched):
        """Runs beside the rest."""
        start = time.perf_counter()
        if bits and bits != self._encoder.bits:
            self._encoder.limit(bits)
        packets = self._encoder.make(picture, key)
        now = time.perf_counter()
        for packet in packets:
            packet.took = now - begun
        if fetched is not None:
            self._took.append((fetched, now - start, begun))
        return packets

    def _best(self):
        """The first way that keeps up, or else the quickest."""
        paces = {way: _paces.get((self._from.chip, self._size(), way)) for way in self._ways}
        best = min((way for way in paces if paces[way]), key=paces.get, default=None)
        for way, pace in paces.items():
            if pace is None:
                # Those that leave more to the processor only get a turn where the graphics chip is far too slow.
                if not best or way[2] == best[2] or paces[best] > SLOW:
                    return way
            elif pace <= ENOUGH:
                return way
        return best

    def _size(self):
        return self._from.size, self.width

    def _judge(self):
        """Whether this way keeps up at this size. If not, another one has a turn."""
        middle = lambda times: sorted(times)[len(times) // 2]
        fetches, makes, begun = zip(*self._took[TRIED // 4:])
        fetching, making, between = middle(fetches), middle(makes), middle([b - a for a, b in zip(begun, begun[1:])])
        self._took = deque(maxlen=0)  # once is enough
        _paces[self._from.chip, self._size(), self._way] = max(fetching, making)
        print(f"Screen: {fetching * 1000:.1f} ms to fetch a picture, {making * 1000:.1f} to make it part of the video, "
              f"{between * 1000:.1f} from one to the next")
        if self._best() != self._way:
            self._start_over()

    def _give_up(self, why):
        print(f"Screen: no video with {' '.join(map(str, self._way))} on {self._from.chip[0]} ({why})")
        # One that has worked may just have been in the way of something, such as another screen that was plugged in.
        _failed[self._from.chip, self._way] += 1 if self._encoder and self._encoder.worked else ENDURED
        self._start_over()

    def _start_over(self):
        self._end_film()
        self._from.close()  # and open again, for a first picture
        self._from = None
        self._start()

    def _end_film(self):
        if self._making:
            wait([self._making])
            self._making = None
        if self._next:
            self._next[0].free()
            self._next = None
        if self._encoder:
            self._encoder.close()
            self._encoder = None
        self._took = []

    def close(self):
        self._end_film()
        if self._maker:
            self._maker.shutdown()
            self._maker = None
        if self._from:
            self._from.close()
            self._from = None


def _monitor(point):
    """The place and size of the monitor with this point."""
    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    user = library("user32")
    user.MonitorFromPoint.restype, user.MonitorFromPoint.argtypes = P, [w.POINT, w.DWORD]
    user.GetMonitorInfoW.argtypes = [P, P]
    info = Info(size=ctypes.sizeof(Info))
    if not user.GetMonitorInfoW(user.MonitorFromPoint(w.POINT(*map(int, point)), 1), ctypes.byref(info)):
        raise ScreenError("Windows shows no screen at the moment.")
    r = info.all
    return r.left, r.top, r.right - r.left, r.bottom - r.top
