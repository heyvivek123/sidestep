"""Makes everything the Mac plays available as a recording device (macOS 14.2 or newer)."""

import ctypes
import os
import platform

import objc
from Foundation import NSUUID

from ..audio import SoundError

NAME = "Sidestep sound"
SYSTEM = 1  # kAudioObjectSystemObject
core = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
foundation = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


def make_main(uid):
    """Make the playback device with this identifier the main one."""
    device, size = ctypes.c_uint32(), ctypes.c_uint32(4)
    foundation.CFStringCreateWithCString.restype = ctypes.c_void_p
    text = ctypes.c_void_p(foundation.CFStringCreateWithCString(None, uid.encode(), 0x08000100))  # UTF-8
    address = _Address(*(int.from_bytes(code, "big") for code in (b"uidd", b"glob")), 0)
    status = core.AudioObjectGetPropertyData(
        SYSTEM, ctypes.byref(address), 8, ctypes.byref(text), ctypes.byref(size), ctypes.byref(device))
    foundation.CFRelease(text)
    if not status and device.value:
        address = _Address(*(int.from_bytes(code, "big") for code in (b"dOut", b"glob")), 0)
        status = core.AudioObjectSetPropertyData(
            SYSTEM, ctypes.byref(address), 0, None, 4, ctypes.byref(device))
    if status or not device.value:
        raise OSError(f"no such device ({status})")


def _own_process():
    """Our own number for the audio system, so that we never record ourselves."""
    address = _Address(*(int.from_bytes(code, "big") for code in (b"id2p", b"glob")), 0)
    pid, found, size = ctypes.c_int32(os.getpid()), ctypes.c_uint32(), ctypes.c_uint32(4)
    core.AudioObjectGetPropertyData(
        SYSTEM, ctypes.byref(address), 4, ctypes.byref(pid), ctypes.byref(size), ctypes.byref(found))
    return [found.value] if found.value else []


class Tap:
    def __init__(self, muted):
        self._tap, self._device = ctypes.c_uint32(), ctypes.c_uint32()
        version = tuple(int(part) for part in platform.mac_ver()[0].split(".")[:2])
        if version < (14, 2):
            raise SoundError("Sharing this Mac's sound needs macOS 14.2 or newer.")
        # Not objc.loadBundle: it wraps every class there is, which takes 250 MB.
        tap = objc.lookUpClass("CATapDescription").alloc().initStereoGlobalTapButExcludeProcesses_(_own_process())
        tap.setName_(NAME)
        tap.setPrivate_(True)
        tap.setMuteBehavior_(2 if muted else 0)  # 2: silent here only while we listen
        self._check(core.AudioHardwareCreateProcessTap(
            ctypes.c_void_p(objc.pyobjc_id(tap)), ctypes.byref(self._tap)))
        from Foundation import NSDictionary
        device = NSDictionary.dictionaryWithDictionary_({
            "name": NAME, "uid": NSUUID.UUID().UUIDString(), "private": True, "stacked": False,
            "tapautostart": True, "taps": [{"uid": tap.UUID().UUIDString(), "drift": True}],
        })
        self._check(core.AudioHardwareCreateAggregateDevice(
            ctypes.c_void_p(objc.pyobjc_id(device)), ctypes.byref(self._device)))

    def _check(self, status):
        if status:
            self.close()
            raise SoundError(f"macOS would not share this Mac's sound ({status}). Allow Sidestep under System "
                             "Settings, Privacy & Security, Screen & System Audio Recording.")

    def close(self):
        if self._device.value:
            core.AudioHardwareDestroyAggregateDevice(self._device)
        if self._tap.value:
            core.AudioHardwareDestroyProcessTap(self._tap)
        self._device.value = self._tap.value = 0
