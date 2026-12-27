"""One more screen for Windows, which another computer shows: a monitor that is not there.

Its driver has to be installed once, by an administrator. From then on Windows treats it as a monitor that is
plugged in, and this person can have it as part of the desktop or not, as with any other. It is only ever part
of it while a computer shows it, as windows would get lost there.
"""

import ctypes
import functools
import os
import struct
import subprocess
import sys
import time
import winreg
from ctypes import wintypes as w
from pathlib import Path

from ..screens import ScreenError
from .com import library

SOURCE = Path(__file__).parent / "display"
HARDWARE = "Root\\MttVDD"
# Where the driver looks for the folder with its settings. Only administrators can write to either.
KEY = "SOFTWARE\\MikeTheTech\\VirtualDisplayDriver"
FOLDER = Path(os.environ["ProgramFiles"]) / "Rybbon Display"
SIZES = ((1280, 800), (1440, 900), (1680, 1050), (1920, 1200), (2560, 1600), (2880, 1800), (3840, 2400),
         (1280, 720), (1920, 1080), (2560, 1440), (3840, 2160))
SETTINGS = """<?xml version='1.0' encoding='utf-8'?>
<vdd_settings>
    <monitors><count>1</count></monitors>
    <gpu><friendlyname>default</friendlyname></gpu>
    <global><g_refresh_rate>60</g_refresh_rate></global>
    <resolutions>
%s
    </resolutions>
    <logging><SendLogsThroughPipe>false</SendLogsThroughPipe><logging>false</logging><debuglogging>false</debuglogging></logging>
    <colour><SDR10bit>false</SDR10bit><HDRPlus>false</HDRPlus><ColourFormat>RGB</ColourFormat></colour>
    <cursor>
        <HardwareCursor>true</HardwareCursor><CursorMaxX>128</CursorMaxX><CursorMaxY>128</CursorMaxY>
        <AlphaCursorSupport>true</AlphaCursorSupport><XorCursorSupportLevel>2</XorCursorSupportLevel>
    </cursor>
</vdd_settings>
""" % "\n".join(f"        <resolution><width>{x}</width><height>{y}</height><refresh_rate>60</refresh_rate></resolution>" for x, y in SIZES)

NOT_INSTALLED = "The extra screen is not installed on this PC."


class _Device(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("name", w.WCHAR * 32), ("label", w.WCHAR * 128), ("flags", w.DWORD),
                ("id", w.WCHAR * 128), ("key", w.WCHAR * 128)]


class _Mode(ctypes.Structure):
    _fields_ = [("device", w.WCHAR * 32), ("version", w.WORD), ("driver", w.WORD), ("size", w.WORD), ("extra", w.WORD),
                ("fields", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("turned", w.DWORD), ("fixed", w.DWORD),
                ("color", ctypes.c_short), ("duplex", ctypes.c_short), ("yres", ctypes.c_short), ("tt", ctypes.c_short),
                ("collate", ctypes.c_short), ("form", w.WCHAR * 32), ("pixels", w.WORD), ("bits", w.DWORD),
                ("width", w.DWORD), ("height", w.DWORD), ("flags", w.DWORD), ("rate", w.DWORD),
                ("rest", w.DWORD * 8)]

    def __init__(self, **values):
        super().__init__(size=ctypes.sizeof(_Mode), **values)


class _Info(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("kind", ctypes.c_byte * 16), ("instance", w.DWORD), ("reserved", ctypes.c_size_t)]


def _user():
    user = library("user32")
    user.EnumDisplayDevicesW.argtypes = w.LPCWSTR, w.DWORD, ctypes.POINTER(_Device), w.DWORD
    user.EnumDisplaySettingsExW.argtypes = w.LPCWSTR, w.DWORD, ctypes.POINTER(_Mode), w.DWORD
    user.ChangeDisplaySettingsExW.argtypes = w.LPCWSTR, ctypes.POINTER(_Mode), w.HWND, w.DWORD, w.LPVOID
    return user


def _displays():
    """Every screen that Windows knows, part of the desktop or not."""
    for i in range(64):
        device = _Device(cb=ctypes.sizeof(_Device))
        if not _user().EnumDisplayDevicesW(None, i, ctypes.byref(device), 0):
            return
        yield device


def _place(name):
    """(left, top, width, height) of a screen that is part of the desktop."""
    mode = _Mode()
    if not _user().EnumDisplaySettingsExW(name, 0xFFFFFFFF, ctypes.byref(mode), 0) or not mode.width:
        return None
    return mode.x, mode.y, mode.width, mode.height


def _ours():
    return next((d for d in _displays() if d.id.lower() == HARDWARE.lower()), None)


def installed():
    return _ours() is not None


def area():
    """Where the extra screen is on the desktop, or None while it is not part of it."""
    device = _ours()
    return _place(device.name) if device and device.flags & 1 else None


def turn_on(wanted, side="right", scale=None):
    """Make it part of the desktop, on that side of the main screen, in the size nearest to the wanted one. Gives its place.

    scale: how much larger everything should be there than on a screen with few pixels, or None to leave that.
    """
    device = _ours()
    if not device:
        raise ScreenError(NOT_INSTALLED)
    width, height = nearest(wanted)
    others = [_place(d.name) for d in _displays() if d.flags & 1 and d.name != device.name]
    main = next((p for p in others if p and p[:2] == (0, 0)), None) or (0, 0, 1920, 1080)
    # Beside everything else on that side, and level with the main screen.
    all_ = [p for p in others if p] or [main]
    left, top = min(p[0] for p in all_), min(p[1] for p in all_)
    right, bottom = max(p[0] + p[2] for p in all_), max(p[1] + p[3] for p in all_)
    x, y = {"left": (left - width, 0), "right": (right, 0), "up": (0, top - height), "down": (0, bottom)}[side]
    _change(device.name, _Mode(fields=0x20 | 0x80000 | 0x100000 | 0x400000, x=x, y=y, width=width, height=height, rate=60))
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if place := area():
            if scale:
                enlarge(scale)
            return place
        time.sleep(.05)
    raise ScreenError("Windows did not turn on the extra screen.")


def turn_off():
    """Take it off the desktop. Windows moves what is there to the other screens."""
    device = _ours()
    if device and device.flags & 1:
        _change(device.name, _Mode(fields=0x20 | 0x80000 | 0x100000))  # no size at all


def _change(name, mode):
    user = _user()
    code = user.ChangeDisplaySettingsExW(name, ctypes.byref(mode), None, 0x1 | 0x10000000, None)  # note it, not yet
    if not code:
        code = user.ChangeDisplaySettingsExW(None, None, None, 0, None)
    if code:
        raise ScreenError(f"Windows did not change the extra screen ({code}).")


def nearest(wanted):
    """The size with the shape of that screen, as sharp as it can show."""
    shape = wanted[0] / wanted[1]
    return min(SIZES, key=lambda s: (round(abs(s[0] / s[1] - shape), 1), abs(s[0] - wanted[0])))


SCALES = (100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500)  # percent, as in the settings of Windows


class _Path(ctypes.Structure):
    _fields_ = [("source_adapter", ctypes.c_int64), ("source", w.UINT), ("rest", ctypes.c_byte * 60)]


def _header(kind, path, more):
    """What Windows wants to know about a screen, with room for that many numbers more."""
    size = 20 + 4 * more
    data = (ctypes.c_byte * size)()
    ctypes.memmove(data, struct.pack("<iIqI", kind, size, path.source_adapter, path.source), 20)
    return data


def _path():
    """How the window system knows the extra screen."""
    user, device = _user(), _ours()
    paths, modes = w.UINT(), w.UINT()
    if not device or user.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes)):
        return None
    found, spare = (_Path * paths.value)(), (ctypes.c_byte * (64 * modes.value))()
    if user.QueryDisplayConfig(2, ctypes.byref(paths), found, ctypes.byref(modes), spare, None):
        return None
    for path in found[:paths.value]:
        name = _header(1, path, 16)
        if not user.DisplayConfigGetDeviceInfo(name) and bytes(name)[20:].decode("utf-16-le").split("\0")[0] == device.name:
            return path
    return None


def enlarge(scale):
    """Set how large text and everything else is on the extra screen, the nearest there is. Windows has no official way
    to do that, only the one its settings use, so it may fail. The person can still set it there."""
    path = _path()
    if not path:
        return
    about = _header(-3, path, 3)
    if _user().DisplayConfigGetDeviceInfo(about):
        return
    least, _, most = struct.unpack("<3i", bytes(about)[20:])  # counted from what Windows recommends
    chosen = min(range(len(SCALES)), key=lambda i: abs(SCALES[i] - scale * 100))
    change = _header(-4, path, 1)
    ctypes.memmove(ctypes.byref(change, 20), struct.pack("<i", max(least, min(most, chosen + least))), 4)
    _user().DisplayConfigSetDeviceInfo(change)


# --- Installing it. From here on, as an administrator.

def ask(what, thing="display"):
    """Have this app do that as an administrator: Windows asks the person first. Waits for it, and says whether it worked."""
    class Execute(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("mask", w.ULONG), ("window", w.HWND), ("verb", w.LPCWSTR), ("file", w.LPCWSTR),
                    ("parameters", w.LPCWSTR), ("directory", w.LPCWSTR), ("show", ctypes.c_int), ("app", w.HINSTANCE),
                    ("list", w.LPVOID), ("type", w.LPCWSTR), ("key", w.HKEY), ("hot", w.DWORD), ("icon", w.HANDLE), ("process", w.HANDLE)]

    arguments = [f"--{what}-{thing}"]
    if not getattr(sys, "frozen", False):
        arguments = ["-m", "sidestep", *arguments]
    about = Execute(size=ctypes.sizeof(Execute), mask=0x40, verb="runas", file=sys.executable,
                    parameters=subprocess.list2cmdline(arguments), show=0)
    if not library("shell32").ShellExecuteExW(ctypes.byref(about)):
        return False  # the answer was no
    kernel, code = library("kernel32"), w.DWORD(1)
    kernel.WaitForSingleObject.argtypes = w.HANDLE, w.DWORD
    kernel.GetExitCodeProcess.argtypes = w.HANDLE, ctypes.POINTER(w.DWORD)
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    kernel.WaitForSingleObject(about.process, 180_000)
    kernel.GetExitCodeProcess(about.process, ctypes.byref(code))
    kernel.CloseHandle(about.process)
    return code.value == 0


@functools.cache
def _telling(name):
    """A part of Windows that says why something failed."""
    return ctypes.WinDLL(name, use_last_error=True)


def _setup():
    setup = _telling("setupapi")
    P = ctypes.c_void_p
    for name, result, *arguments in (
            ("SetupDiCreateDeviceInfoList", P, P, w.HWND), ("SetupDiDestroyDeviceInfoList", w.BOOL, P),
            ("SetupDiCreateDeviceInfoW", w.BOOL, P, w.LPCWSTR, P, w.LPCWSTR, w.HWND, w.DWORD, P),
            ("SetupDiSetDeviceRegistryPropertyW", w.BOOL, P, P, w.DWORD, P, w.DWORD),
            ("SetupDiGetDeviceRegistryPropertyW", w.BOOL, P, P, w.DWORD, P, P, w.DWORD, P),
            ("SetupDiCallClassInstaller", w.BOOL, w.UINT, P, P), ("SetupDiEnumDeviceInfo", w.BOOL, P, w.DWORD, P),
            ("SetupDiGetClassDevsW", P, P, w.LPCWSTR, w.HWND, w.DWORD)):
        function = getattr(setup, name)
        function.restype, function.argtypes = result, arguments
    return setup


def _check(worked, what):
    if not worked:
        raise OSError(f"{what}: Windows says {ctypes.get_last_error() & 0xFFFFFFFF:#x}")


DISPLAYS = (ctypes.c_byte * 16)(*bytes.fromhex("68e9364d25e3ce11bfc108002be10318"))


def _installed_devices(setup, devices):
    """The entries of the driver, however many there are."""
    i = 0
    while True:
        info = _Info(size=ctypes.sizeof(_Info))
        if not setup.SetupDiEnumDeviceInfo(devices, i, ctypes.byref(info)):
            return
        text = ctypes.create_unicode_buffer(512)
        if (setup.SetupDiGetDeviceRegistryPropertyW(devices, ctypes.byref(info), 1, None, text, ctypes.sizeof(text), None)
                and text.value.lower() == HARDWARE.lower()):
            yield info
        i += 1


def install():
    """Install the driver, with one screen that is not part of the desktop."""
    if not (SOURCE / "MttVDD.inf").exists():
        raise OSError("this copy of Rybbon was made without it")
    if installed():
        return
    FOLDER.mkdir(exist_ok=True)
    (FOLDER / "vdd_settings.xml").write_text(SETTINGS, "utf-8")
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, "VDDPATH", 0, winreg.REG_SZ, str(FOLDER))
    setup = _setup()
    devices = setup.SetupDiCreateDeviceInfoList(DISPLAYS, None)
    try:
        info = _Info(size=ctypes.sizeof(_Info))
        _check(setup.SetupDiCreateDeviceInfoW(devices, "Display", DISPLAYS, None, None, 1, ctypes.byref(info)), "a new device")
        hardware = ctypes.create_unicode_buffer(HARDWARE + "\0")
        _check(setup.SetupDiSetDeviceRegistryPropertyW(devices, ctypes.byref(info), 1, hardware, ctypes.sizeof(hardware)), "its name")
        _check(setup.SetupDiCallClassInstaller(0x19, devices, ctypes.byref(info)), "registering it")
        try:
            reboot = w.BOOL()
            _check(_telling("newdev").UpdateDriverForPlugAndPlayDevicesW(
                None, w.LPCWSTR(HARDWARE), w.LPCWSTR(str(SOURCE / "MttVDD.inf")), 1, ctypes.byref(reboot)), "the driver")
        except OSError:
            setup.SetupDiCallClassInstaller(0x5, devices, ctypes.byref(info))  # leave nothing half done
            raise
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)
    end = time.monotonic() + 20
    while not installed():
        if time.monotonic() > end:
            raise OSError("the screen did not appear")
        time.sleep(.2)
    time.sleep(2)  # Windows makes a new monitor part of the desktop by itself
    turn_off()


def by_us():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return Path(winreg.QueryValueEx(key, "VDDPATH")[0]) == FOLDER
    except OSError:
        return False


def remove():
    """Take the driver off this PC, if it came with Rybbon."""
    if not by_us():
        return
    setup = _setup()
    devices = setup.SetupDiGetClassDevsW(DISPLAYS, None, None, 0)
    try:
        for info in list(_installed_devices(setup, devices)):
            _check(setup.SetupDiCallClassInstaller(0x5, devices, ctypes.byref(info)), "removing it")
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)
    for path in (Path(os.environ["SystemRoot"]) / "INF").glob("oem*.inf"):
        data = path.read_bytes()
        if "MttVDD.dll".encode("utf-16-le") in data or b"MttVDD.dll" in data:
            subprocess.run(["pnputil", "/delete-driver", path.name], creationflags=0x08000000)
    winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, KEY, winreg.KEY_WOW64_64KEY)
    (FOLDER / "vdd_settings.xml").unlink(missing_ok=True)
    try:
        FOLDER.rmdir()
    except OSError:
        pass
