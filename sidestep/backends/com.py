"""Just enough of COM to use the parts of Windows that need it."""

import ctypes
import uuid
from ctypes import wintypes as w

P = ctypes.c_void_p


def guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


class Failed(OSError):
    def __init__(self, what, code):
        super().__init__(f"{what}: {code & 0xFFFFFFFF:#x}")
        self.code = code & 0xFFFFFFFF


class Com:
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
            raise Failed(f"method {number}", code)
        return Com(found)

    def cast(self, kind):
        return self.get(0, ctypes.byref(guid(kind)))

    def free(self):
        if self.pointer:
            self.call(2, returns=w.ULONG)
            self.pointer = None


def check(what, code):
    if code < 0:
        raise Failed(what, code)
