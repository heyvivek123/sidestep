"""Records everything Windows plays except what this program plays itself.

The microphone of another computer is played into a virtual cable. If that is the main
output, people would hear themselves without this. Needs Windows 10 version 2004.
"""

import ctypes
import os
import threading
from ctypes import wintypes as w

from .volume import _call, _guid, _method, _release

AUDIO_CLIENT = _guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
CAPTURE_CLIENT = _guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
# What the object we hand to Windows answers to: itself, IUnknown, and being callable from any thread.
KNOWN = {_guid(text).raw for text in (
    "41D949AB-9862-444A-80F6-C261334DA5EB", "00000000-0000-0000-C000-000000000046",
    "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")}
NO_INTERFACE = ctypes.c_long(0x80004002).value

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateEventW.restype = w.HANDLE
kernel32.CreateEventW.argtypes = (ctypes.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
kernel32.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)
kernel32.CloseHandle.argtypes = (w.HANDLE,)
kernel32.GetCurrentThread.restype = w.HANDLE
kernel32.SetThreadPriority.argtypes = (w.HANDLE, ctypes.c_int)


class _Params(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_int), ("process", w.DWORD), ("mode", ctypes.c_int)]


class _Variant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                ("size", w.ULONG), ("data", ctypes.c_void_p)]


class _Format(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes", w.DWORD),
                ("frame", w.WORD), ("bits", w.WORD), ("extra", w.WORD)]


class _Finished:
    """The object Windows calls once the recording device is ready."""

    def __init__(self):
        self.done = threading.Event()
        pointer = ctypes.c_void_p
        query = ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer, ctypes.POINTER(pointer))(self._query)
        count = ctypes.WINFUNCTYPE(w.ULONG, pointer)(lambda this: 1)  # we keep it alive ourselves
        completed = ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer)(self._completed)
        self._functions = query, count, completed
        self._table = (pointer * 4)(*(ctypes.cast(f, pointer) for f in (query, count, count, completed)))
        self.object = pointer(ctypes.addressof(self._table))
        self.address = pointer(ctypes.addressof(self.object))

    def _query(self, this, wanted, found):
        known = ctypes.string_at(wanted, 16) in KNOWN
        found[0] = this if known else None
        return 0 if known else NO_INTERFACE

    def _completed(self, this, operation):
        self.done.set()
        return 0


class Loopback:
    def __init__(self, rate, emit):
        """Raises OSError where Windows cannot do this."""
        self.stop_callback = None
        self._rate, self._emit = rate, emit
        self._ready, self._stop = threading.Event(), False
        self._error = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._error:
            raise self._error

    def close(self):
        self._stop = True
        self._thread.join()

    def _run(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        client, capture = ctypes.c_void_p(), ctypes.c_void_p()
        event = kernel32.CreateEventW(None, False, False, None)
        try:
            self._open(client, capture, event)
            self._ready.set()
            kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 2)
            self._record(capture, event)
        except OSError as e:
            if not self._ready.is_set():
                self._error = e
            elif self.stop_callback and not self._stop:
                self.stop_callback()
        finally:
            if client:
                try:
                    _call(client, 11)
                except OSError:
                    pass
            _release(capture)
            _release(client)
            kernel32.CloseHandle(event)
            ctypes.windll.ole32.CoUninitialize()
            self._ready.set()

    def _open(self, client, capture, event):
        try:
            activate = ctypes.OleDLL("mmdevapi").ActivateAudioInterfaceAsync
        except AttributeError as e:
            raise OSError("not supported") from e
        params = _Params(1, os.getpid(), 1)  # by process; all but this one
        variant = _Variant(65, size=ctypes.sizeof(params), data=ctypes.addressof(params))
        self._finished, operation = _Finished(), ctypes.c_void_p()
        activate(w.LPCWSTR("VAD\\Process_Loopback"), AUDIO_CLIENT, ctypes.byref(variant),
                 self._finished.address, ctypes.byref(operation))
        try:
            if not self._finished.done.wait(5):
                raise OSError("no answer")
            result = ctypes.c_long()
            _call(operation, 3, ctypes.byref(result), ctypes.byref(client))
            if result.value < 0:
                raise OSError(f"refused ({result.value:#x})")
        finally:
            _release(operation)
        layout = _Format(1, 2, self._rate, self._rate * 4, 4, 16, 0)
        flags = 0x20000 | 0x40000 | 0x80000000  # loopback, tell us by event, convert to our format
        _call(client, 3, ctypes.c_int(0), w.DWORD(flags), ctypes.c_longlong(200_000), ctypes.c_longlong(0),
              ctypes.byref(layout), None)
        _call(client, 13, w.HANDLE(event))
        _call(client, 14, CAPTURE_CLIENT, ctypes.byref(capture))
        _call(client, 10)

    def _record(self, capture, event):
        # Prepared once, as this runs a hundred times a second.
        data, frames, flags = ctypes.c_void_p(), ctypes.c_uint32(), w.DWORD()
        pointer = ctypes.c_void_p
        get = _method(capture, 3, pointer, pointer, pointer, pointer, pointer)
        done, waiting = _method(capture, 4, ctypes.c_uint32), _method(capture, 5, pointer)
        to_data, to_frames, to_flags = ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags)
        while not self._stop:
            kernel32.WaitForSingleObject(event, 100)
            while not self._stop:
                waiting(capture, to_frames)
                if not frames.value:
                    break
                get(capture, to_data, to_frames, to_flags, None, None)
                size = frames.value * 4
                # 2 marks silence, whatever the data holds.
                sound = bytes(size) if flags.value & 2 or not data else ctypes.string_at(data, size)
                done(capture, frames.value)
                self._emit(sound)
