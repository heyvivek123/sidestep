"""Pictures of a Windows screen, from Desktop Duplication. It hands one over only when something changed.

Where that does not work, such as on a turned monitor, the slower way that always does is used.
"""

import ctypes
import time
from ctypes import wintypes as w

from PIL import Image, ImageGrab

from ..screens import ScreenError, shrink

TIMEOUT, LOST = 0x887A0027, 0x887A0026
P = ctypes.c_void_p
FACTORY = "770aae78-f26f-4dba-a829-253c83d1b387"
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


def _guid(text):
    import uuid
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


class _Failed(OSError):
    def __init__(self, what, code):
        super().__init__(f"{what}: {code & 0xFFFFFFFF:#x}")
        self.code = code & 0xFFFFFFFF


class _Com:
    """A COM object whose methods are called by their number."""

    def __init__(self, pointer):
        self.pointer = pointer

    def call(self, number, *args, returns=ctypes.c_long):
        table = ctypes.cast(ctypes.cast(self.pointer, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        types = [type(a) if isinstance(a, ctypes._SimpleCData) else P for a in args]
        return ctypes.WINFUNCTYPE(returns, P, *types)(table[number])(self.pointer, *args)

    def get(self, number, *args):
        """Call a method whose last argument is where the new object goes."""
        found = P()
        code = self.call(number, *args, ctypes.byref(found))
        if code < 0:
            raise _Failed(f"method {number}", code)
        return _Com(found)

    def cast(self, guid):
        return self.get(0, ctypes.byref(_guid(guid)))

    def free(self):
        if self.pointer:
            self.call(2, returns=w.ULONG)
            self.pointer = None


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
        code = ctypes.WinDLL("dxgi").CreateDXGIFactory1(ctypes.byref(_guid(FACTORY)), ctypes.byref(found))
        if code < 0:
            raise _Failed("factory", code)
        factory = self._hold(_Com(found))
        adapter, output = self._find(factory, area)
        device, context = P(), P()
        code = ctypes.WinDLL("d3d11").D3D11CreateDevice(
            adapter.pointer, 0, None, 0x20, None, 0, 7, ctypes.byref(device), None, ctypes.byref(context))
        if code < 0:
            raise _Failed("device", code)
        self.context, self.device = self._hold(_Com(context)), self._hold(_Com(device))
        self.source = self._hold(self._hold(output.cast(OUTPUT)).get(22, self.device.pointer))
        size = _TextureDesc(area[2], area[3], 1, 1, 87, 1, 0, 3, 0, 0x20000, 0)  # for the processor to read
        self.copy = self._hold(self.device.get(5, ctypes.byref(size), None))
        self.size = area[2], area[3]

    def _find(self, factory, area):
        """The graphics card and output that this part of the desktop is shown by."""
        for i in range(16):
            try:
                adapter = self._hold(factory.get(12, w.UINT(i)))
            except _Failed:
                break
            for j in range(16):
                try:
                    output = self._hold(adapter.get(7, w.UINT(j)))
                except _Failed:
                    break
                about = _OutputDesc()
                output.call(7, ctypes.byref(about))
                r = about.area
                if about.attached and (r.left, r.top, r.right - r.left, r.bottom - r.top) == area:
                    if about.rotation > 1:
                        raise OSError("a turned monitor")
                    return adapter, output
        raise OSError("no such output")

    def take(self, timeout, width):
        """The newest picture, or None when nothing changes in this time."""
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            frame, resource = _Frame(), P()
            code = self.source.call(8, w.UINT(max(1, int(left * 1000))), ctypes.byref(frame), ctypes.byref(resource))
            if code & 0xFFFFFFFF == TIMEOUT:
                return None
            if code < 0:
                raise _Failed("next picture", code)
            changed = frame.presented != 0  # otherwise only the cursor has moved
            resource = _Com(resource)
            try:
                if changed:
                    texture = resource.cast(TEXTURE)
                    self.context.call(47, self.copy.pointer, texture.pointer, returns=None)
                    texture.free()
            finally:
                resource.free()
                self.source.call(14)
            if changed:
                return self._read(width)
        return None

    def _read(self, width):
        mapped = _Mapped()
        code = self.context.call(14, self.copy.pointer, w.UINT(0), w.UINT(1), w.UINT(0), ctypes.byref(mapped))
        if code < 0:
            raise _Failed("reading", code)
        try:
            data = (ctypes.c_ubyte * (mapped.pitch * self.size[1])).from_address(mapped.data)
            return shrink(Image.frombuffer("RGBX", self.size, data, "raw", "RGBX", mapped.pitch, 1), width)
        finally:
            self.context.call(15, self.copy.pointer, w.UINT(0), returns=None)

    def close(self):
        while self._held:
            self._held.pop().free()


class Camera:
    def __init__(self, width, near):
        self.width, self.area = width, _monitor(near or (0, 0))
        self._last, self._fast, self._tried = None, None, 0.0
        self._slow = False
        self._start()

    def _start(self):
        self._tried = time.monotonic()
        try:
            self._fast = _Duplication(self.area)
        except _Failed as e:
            # Not allowed for a moment while Windows shows the lock screen or asks for an administrator.
            self._slow = e.code != 0x80070005
            print(f"Screen: the slower way is used ({e})")
        except OSError as e:
            self._slow = True
            print(f"Screen: the slower way is used ({e})")

    def take(self, timeout):
        """The newest picture as JPEG, or None when nothing changes in this time."""
        if not self._fast and not self._slow and time.monotonic() - self._tried > 1:
            self._start()
        if self._fast:
            try:
                return self._fast.take(timeout, self.width)
            except _Failed as e:
                if e.code != LOST:
                    print(f"Screen: {e}")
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

    def close(self):
        if self._fast:
            self._fast.close()
            self._fast = None


def _monitor(point):
    """The place and size of the monitor with this point."""
    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    user = ctypes.WinDLL("user32")
    user.MonitorFromPoint.restype, user.MonitorFromPoint.argtypes = P, [w.POINT, w.DWORD]
    user.GetMonitorInfoW.argtypes = [P, P]
    info = Info(size=ctypes.sizeof(Info))
    if not user.GetMonitorInfoW(user.MonitorFromPoint(w.POINT(*map(int, point)), 1), ctypes.byref(info)):
        raise ScreenError("Windows shows no screen at the moment.")
    r = info.all
    return r.left, r.top, r.right - r.left, r.bottom - r.top
