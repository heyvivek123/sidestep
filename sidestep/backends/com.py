"""Just enough of COM to use the parts of Windows that need it."""

import ctypes
import functools
import uuid
from ctypes import wintypes as w

P = ctypes.c_void_p


@functools.cache
def library(name):
    """A part of Windows. Looked up once: each time costs memory, and video needs them hundreds of times a second."""
    return ctypes.WinDLL(name)


@functools.cache
def guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


class Failed(OSError):
    def __init__(self, what, code):
        super().__init__(f"{what}: {code & 0xFFFFFFFF:#x}")
        self.code = code & 0xFFFFFFFF


@functools.cache
def _method(address, returns, *types):
    """Kept, as there are few, and making one takes longer than most calls."""
    return ctypes.WINFUNCTYPE(returns, P, *types)(address)


class Com:
    """A COM object whose methods are called by their number."""

    def __init__(self, pointer):
        self.pointer = pointer

    def call(self, number, *args, returns=ctypes.c_long):
        table = ctypes.cast(ctypes.cast(self.pointer, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        types = (type(a) if isinstance(a, ctypes._SimpleCData) else P for a in args)
        return _method(table[number], returns, *types)(self.pointer, *args)

    def get(self, number, *args):
        """Call a method whose last argument is where the new object goes."""
        found = P()
        code = self.call(number, *args, ctypes.byref(found))
        if code < 0:
            raise Failed(f"method {number}", code)
        return Com(found)

    def cast(self, kind):
        return self.get(0, ctypes.byref(guid(kind)))

    def share(self):
        """The same once more, to be freed by itself."""
        self.call(1, returns=w.ULONG)
        return Com(self.pointer)

    def free(self):
        if self.pointer:
            self.call(2, returns=w.ULONG)
            self.pointer = None


def check(what, code):
    if code < 0:
        raise Failed(what, code)
