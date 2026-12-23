"""Asks the system and the Wi-Fi to pass our small, urgent messages on quickly.

All of this only helps where it is supported, so failures are ignored.
"""

import socket
import sys

_flows = None  # the handle that keeps our sockets marked on Windows


def hurry(sock):
    """Mark a connected socket as carrying input or sound. May block for a moment."""
    try:
        if sys.platform == "win32":
            _add_flow(sock.fileno())
        elif sys.platform == "darwin":
            sock.setsockopt(socket.SOL_SOCKET, 0x1116, 4)  # SO_NET_SERVICE_TYPE, voice
        elif sock.family == socket.AF_INET:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, 0xB8)
    except (OSError, AttributeError, ValueError):
        pass


def _add_flow(number):
    import ctypes
    from ctypes import wintypes as w
    global _flows
    qwave = ctypes.WinDLL("qwave")
    if _flows is None:
        handle, version = w.HANDLE(), (w.USHORT * 2)(1, 0)
        if not qwave.QOSCreateHandle(version, ctypes.byref(handle)):
            return
        _flows = handle
    flow = w.ULONG(0)
    # 4 is voice; 2 asks for no measurements of the connection.
    qwave.QOSAddSocketToFlow(_flows, ctypes.c_size_t(number), None, ctypes.c_int(4), w.DWORD(2), ctypes.byref(flow))


class CalmWifi:
    """While open, Windows does not interrupt the Wi-Fi to look for other networks."""

    def __init__(self):
        self._handle = None
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes as w
        try:
            self._wlan = wlan = ctypes.WinDLL("wlanapi")
        except OSError:  # no Wi-Fi support installed
            return
        handle, version, found = w.HANDLE(), w.DWORD(), ctypes.c_void_p()
        if wlan.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
            return
        self._handle = handle
        if wlan.WlanEnumInterfaces(handle, None, ctypes.byref(found)):
            return
        try:
            for i in range(w.DWORD.from_address(found.value).value):
                adapter = ctypes.c_void_p(found.value + 8 + i * 532)  # starts with its identifier
                on = w.BOOL(True)
                wlan.WlanSetInterface(handle, adapter, 3, 4, ctypes.byref(on), None)  # 3: media streaming mode
        finally:
            wlan.WlanFreeMemory(found)

    def close(self):
        if self._handle:
            self._wlan.WlanCloseHandle(self._handle, None)
            self._handle = None
