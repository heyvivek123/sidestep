"""Pictures of a Windows screen, from Desktop Duplication. It hands one over only when something changed.

Where that does not work, such as on a turned monitor, the slower way that always does is used.
"""

import ctypes
import time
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
_useless = []  # those that did not work here
OUTPUT = "00cddea8-939b-4b83-a340-a685226666cc"
TEXTURE = "6f15aaf2-d208-4e89-9ab4-489535d34f9c"


class _OutputDesc(ctypes.Structure):
    _fields_ = [("name", w.WCHAR * 32), ("area", w.RECT), ("attached", w.BOOL), ("rotation", w.UINT), ("monitor", w.HMONITOR)]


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
        """Get the newest picture for read(). False when nothing changes in this time."""
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            frame, resource = _Frame(), P()
            code = self.source.call(8, w.UINT(max(1, int(left * 1000))), ctypes.byref(frame), ctypes.byref(resource))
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
        self._ways = [way for way in WAYS if way[0] in video and way not in _useless]
        self.key = False  # whether the next picture has to stand by itself
        self.bits = None  # that a video may take a second, if it is to be fewer than usual
        self._last, self._fast, self._tried = None, None, 0.0
        self._slow, self._said = False, None
        self._start()

    def _start(self):
        self._tried = time.monotonic()
        try:
            self._fast = _Duplication(self.area)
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
        now = time.monotonic()
        self._due = max(self._due + 1 / RATE, now - 1 / RATE)
        time.sleep(max(0, self._due - now))
        new = self._fast.grab(min(timeout, .05) if self._again or self.key else timeout)
        begun = time.perf_counter()
        if not new and not (self._encoder and (self._again or self.key)):
            return None
        try:
            if not self._encoder:
                from .winvideo import Encoder
                codec, chip, all_on_chip = self._ways[0]
                self._encoder = Encoder(self._fast.size, self.width, codec, chip, self._fast.on_chip() if all_on_chip else None)
                print(f"Screen: video of {self._encoder.size[0]} x {self._encoder.size[1]} by {self._encoder.how}")
            key, self.key = self.key, False
            if self.bits and self.bits != self._encoder.bits:
                self._encoder.limit(self.bits)
            if new:
                self._again = REPEATS
                packets = self._encoder.add_texture(key) if self._fast.texture else self._fast.read(lambda address, pitch: self._encoder.add(address, pitch, key))
            else:
                self._again -= self._again > 0
                packets = self._encoder.again(key)
        except OSError as e:
            print(f"Screen: no video with {' '.join(map(str, self._ways[0]))} ({e})")
            _useless.append(self._ways.pop(0))
            self._end_film()
            self._fast.close()  # and open again, for a first picture
            self._fast = None
            self._start()
            return None
        for packet in packets:
            packet.took = time.perf_counter() - begun
        return packets or None

    def _end_film(self):
        if self._encoder:
            self._encoder.close()
            self._encoder = None

    def close(self):
        self._end_film()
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
