"""Pictures of a Windows screen, from Desktop Duplication. It hands one over only when something changed.

Where that does not work, such as on a turned monitor, the slower way that always does is used.
"""

import ctypes
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, wait
from ctypes import wintypes as w

from PIL import Image, ImageGrab

from ..screens import ScreenError, shrink
from ..video import RATE, REPEATS
from .com import Com, Failed, P, guid, library

TIMEOUT, LOST = 0x887A0027, 0x887A0026
FACTORY = "770aae78-f26f-4dba-a829-253c83d1b387"
# How to make video, the best first: the format, whether the graphics chip makes it, and whether it also gets the picture ready.
WAYS = ("hevc", True, True), ("h264", True, True), ("hevc", True, False), ("h264", True, False), ("h264", False, False)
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


class _Duplication:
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
        self.texture = None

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

    def picture(self, width):
        def shrunk(address, pitch):
            data = (ctypes.c_ubyte * (pitch * self.size[1])).from_address(address)
            return shrink(Image.frombuffer("RGBX", self.size, data, "raw", "RGBX", pitch, 1), width)
        return self.read(shrunk)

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
        self._last, self._fast, self._tried = None, None, 0.0
        self._slow, self._said = False, None
        self._start()

    def _start(self):
        self._tried = time.monotonic()
        try:
            self._fast = _Duplication(self.area)
            self._ways = [way for way in WAYS if way[0] in self._video and _failed[self._fast.chip, way] < ENDURED]
        except Failed as e:
            # Not allowed for a moment while Windows shows the lock screen or asks for an administrator, and
            # not possible while another part of this app has it, for one more computer that looks.
            self._slow = e.code not in (0x80070005, 0x80070057)
            if str(e) != self._said:
                self._said = str(e)
                print(f"Screen: the slower way is used ({e})")
        except OSError as e:
            self._slow = True
            print(f"Screen: the slower way is used ({e})")

    def take(self, timeout):
        """The newest picture, or None when nothing changes in this time: JPEG, or packets of video if that was asked for."""
        if not self._fast and not self._slow and time.monotonic() - self._tried > 1:
            self._start()
        if self._fast:
            try:
                if self._ways:
                    return self._film(timeout)
                return self._fast.picture(self.width) if self._fast.grab(timeout) else None
            except Failed as e:
                if e.code != LOST:
                    print(f"Screen: {e}")
                self._end_film()
                self._fast.close()
                self._fast = None
                self._tried = 0.0
                time.sleep(.1)
                return None
        left, top, width, height = self.area
        try:
            image = ImageGrab.grab((left, top, left + width, top + height), all_screens=True, include_layered_windows=True)
        except OSError:  # the lock screen
            time.sleep(timeout)
            return None
        data = shrink(image, self.width)
        if data == self._last:
            time.sleep(min(timeout, .1))
            return None
        self._last = data
        return data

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
                new = early <= 0 and not self._making.done() and self._fast.grab(0)
            elif early > 0:
                time.sleep(min(early, end - now))
                continue
            else:
                new = self._fast.grab(min(end - now, .05) if self._again or self.key else end - now)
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
            self._encoder = Encoder(self._fast.size, self.width, codec, chip, self._fast.on_chip() if all_on_chip else None, self._fast.chip[1])
            self._maker = self._maker or ThreadPoolExecutor(1)
            print(f"Screen: video of {self._encoder.size[0]} x {self._encoder.size[1]} by {self._encoder.how}, on {self._fast.chip[0]}")
        if new:
            self._again = REPEATS
            picture = self._encoder.fetch_texture() if self._fast.texture else self._fast.read(self._encoder.fetch)
        else:
            self._again -= self._again > 0
            picture = self._encoder.last()
        if picture:
            key, self.key = self.key, False
            self._next = picture, key, self.bits, begun, time.perf_counter() - begun if new else None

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
            self._took.append((fetched, now - start))
        return packets

    def _best(self):
        """The first way that keeps up, or else the quickest."""
        paces = {way: _paces.get((self._fast.chip, self._size(), way)) for way in self._ways}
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
        return self._fast.size, self.width

    def _judge(self):
        """Whether this way keeps up at this size. If not, another one has a turn."""
        fetching, making = (sorted(times)[len(times) // 2] for times in zip(*self._took[TRIED // 4:]))
        self._took = deque(maxlen=0)  # once is enough
        _paces[self._fast.chip, self._size(), self._way] = max(fetching, making)
        print(f"Screen: {fetching * 1000:.1f} ms to fetch a picture, {making * 1000:.1f} to make it part of the video")
        if self._best() != self._way:
            self._start_over()

    def _give_up(self, why):
        print(f"Screen: no video with {' '.join(map(str, self._way))} on {self._fast.chip[0]} ({why})")
        # One that has worked may just have been in the way of something, such as another screen that was plugged in.
        _failed[self._fast.chip, self._way] += 1 if self._encoder and self._encoder.worked else ENDURED
        self._start_over()

    def _start_over(self):
        self._end_film()
        self._fast.close()  # and open again, for a first picture
        self._fast = None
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
        if self._fast:
            self._fast.close()
            self._fast = None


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
