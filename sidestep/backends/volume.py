"""Mutes the Windows speakers while their sound plays on another computer."""

import ctypes
import uuid
from ctypes import wintypes as w

from ..config import config_dir
from .com import check, Com, library, P

ole32 = ctypes.OleDLL("ole32")


def _guid(text):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


ENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
IENUMERATOR = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
POLICY = _guid("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9")
IPOLICY = _guid("F8679F50-850A-41CF-9C72-430F290290C8")
IVOLUME = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")


class _Value(ctypes.Structure):
    """A setting of a device; only numbers are read."""
    _fields_ = [("kind", ctypes.c_ushort), ("_", ctypes.c_ushort * 3), ("number", ctypes.c_uint32), ("more", ctypes.c_uint32 * 3)]


FORM = ctypes.create_string_buffer(uuid.UUID("1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E").bytes_le + bytes(4), 20)


def _method(this, index, *kinds):
    """A COM method, by its place in the interface. It raises OSError when it fails."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds)(table[index])


def _call(this, index, *arguments):
    kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in arguments]
    return _method(this, index, *kinds)(this, *arguments)


def _release(this):
    if this:
        table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)(table[2])(this)


class _Speakers:
    """The volume control of one playback device, the default one without an id."""

    def __init__(self, id_=None):
        self._ready = ctypes.windll.ole32.CoInitializeEx(None, 0) >= 0
        enumerator, device, self.control = (ctypes.c_void_p() for _ in range(3))
        name = w.LPWSTR()
        try:
            ole32.CoCreateInstance(ENUMERATOR, None, 23, IENUMERATOR, ctypes.byref(enumerator))
            if id_:
                _call(enumerator, 5, w.LPCWSTR(id_), ctypes.byref(device))
            else:
                _call(enumerator, 4, ctypes.c_int(0), ctypes.c_int(0), ctypes.byref(device))
            _call(device, 5, ctypes.byref(name))
            self.id = name.value
            _call(device, 3, IVOLUME, w.DWORD(23), None, ctypes.byref(self.control))
        except OSError:
            self.close()
            raise
        finally:
            ctypes.windll.ole32.CoTaskMemFree(name)
            _release(device)
            _release(enumerator)

    @property
    def muted(self):
        value = w.BOOL()
        _call(self.control, 15, ctypes.byref(value))
        return bool(value)

    @muted.setter
    def muted(self, value):
        _call(self.control, 14, w.BOOL(value), None)

    def close(self):
        _release(self.control)
        self.control = None
        if self._ready:
            ctypes.windll.ole32.CoUninitialize()
            self._ready = False


def make_main(id_):
    """Make a playback device the main one for all uses. Windows has no documented call for
    this, but its own sound settings and many programs use this one."""
    ready = ctypes.windll.ole32.CoInitializeEx(None, 0) >= 0
    policy = ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(POLICY, None, 23, IPOLICY, ctypes.byref(policy))
        for use in range(3):
            _call(policy, 13, w.LPCWSTR(id_), ctypes.c_int(use))
    finally:
        _release(policy)
        if ready:
            ctypes.windll.ole32.CoUninitialize()


def earphones():
    """Identifiers of the headphones and headsets that are plugged in. Asked often."""
    ole = library("ole32")
    ready = ole.CoInitializeEx(None, 0) >= 0
    held = []

    def hold(thing):
        held.append(thing)
        return thing
    try:
        found = P()
        check("sound devices", ole.CoCreateInstance(ENUMERATOR, None, 23, IENUMERATOR, ctypes.byref(found)))
        devices = hold(hold(Com(found)).get(3, ctypes.c_int(0), w.DWORD(1)))  # what plays, and is plugged in
        count, worn = w.UINT(), set()
        check("count", devices.call(3, ctypes.byref(count)))
        for i in range(count.value):
            device = hold(devices.get(4, w.UINT(i)))
            form = _Value()
            if hold(device.get(4, w.DWORD(0))).call(5, FORM, ctypes.byref(form)) < 0:
                continue
            if form.kind == 19 and form.number in (3, 5):  # headphones, a headset
                name = P()
                check("name", device.call(5, ctypes.byref(name)))
                worn.add(ctypes.wstring_at(name.value))
                ole.CoTaskMemFree(name)
        return worn
    finally:
        for thing in reversed(held):
            thing.free()
        if ready:
            ole.CoUninitialize()


def _note():
    # Remembers what we muted, so that a crash does not leave the computer silent.
    return config_dir() / "muted"


def mute():
    try:
        speakers = _Speakers()
    except OSError:
        return
    try:
        if not speakers.muted:
            _note().parent.mkdir(parents=True, exist_ok=True)
            _note().write_text(speakers.id, "utf-8")
            speakers.muted = True
    finally:
        speakers.close()


def unmute():
    """Undo mute(). Speakers the user had muted stay that way."""
    try:
        id_ = _note().read_text("utf-8")
    except OSError:
        return
    try:
        speakers = _Speakers(id_)
        try:
            speakers.muted = False
        finally:
            speakers.close()
    except OSError:
        pass  # that device is gone
    _note().unlink(missing_ok=True)
