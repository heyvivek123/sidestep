"""The camera that other programs on Windows see. packaging/build_camera.py makes its library.

Programs load that library themselves, so it has to be known to Windows. Registering it for this
person alone needs no administrator.
"""

import ctypes
import hashlib
import os
import shutil
import winreg
from pathlib import Path

from ..screens import ScreenError
from ..webcam import SIZE

SOURCE = Path(__file__).parent / "camera/sidestep-camera.dll"
NAME = "Rybbon Camera"
# Not in the app's folder, where programs that use the camera would get in the way of an update, and not
# with the settings, which other programs may be kept from reading.
FOLDER = Path(os.environ["LOCALAPPDATA"]) / "Sidestep Camera"
ID = "{5B1D2C7E-93A4-4E0B-8C56-2F7A61D0E9B3}"
CLASSES = "Software\\Classes\\CLSID\\"
INPUTS = CLASSES + "{860BB310-5D01-11D0-BD3B-00A0C911CE86}\\Instance\\"
LISTED = INPUTS + NAME  # among the video inputs
BEFORE = INPUTS + "Sidestep Camera"  # its name up to 0.13
FILTER = bytes.fromhex(
    "0200000000002000010000000000000030706933080000000000000001000000000000000000000030747933"
    "0000000038000000480000007669647300001000800000aa00389b7100000000000000000000000000000000")  # as DllRegisterServer writes it: one output, of video


def _write(path, **values):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        for name, value in values.items():
            kind = winreg.REG_BINARY if isinstance(value, bytes) else winreg.REG_SZ
            winreg.SetValueEx(key, "" if name == "default" else name, 0, kind, value)


def _library():
    """The copy that programs load."""
    if not SOURCE.exists():
        raise ScreenError("This copy of Rybbon was made without the camera.")
    data = SOURCE.read_bytes()
    path = FOLDER / hashlib.sha256(data).hexdigest()[:12] / SOURCE.name
    if not path.exists() or path.read_bytes() != data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for old in FOLDER.iterdir():
        if old != path.parent:
            shutil.rmtree(old, ignore_errors=True)  # stays while a program has it open
    return path


def forget():
    """Take the camera off the lists of other programs."""
    _remove(LISTED, BEFORE, CLASSES + ID + "\\InprocServer32", CLASSES + ID)
    shutil.rmtree(FOLDER, ignore_errors=True)


def _remove(*paths):
    for path in paths:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass


class Camera:
    def __init__(self):
        path = _library()
        _remove(BEFORE)
        _write(CLASSES + ID, default=NAME)
        _write(CLASSES + ID + "\\InprocServer32", default=str(path), ThreadingModel="Both")
        _write(LISTED, FriendlyName=NAME, CLSID=ID, FilterData=FILTER)
        self._library = library = ctypes.CDLL(str(path))
        library.scCreateCamera.restype = ctypes.c_void_p
        library.scCreateCamera.argtypes = ctypes.c_int, ctypes.c_int, ctypes.c_float
        library.scSendFrame.argtypes = ctypes.c_void_p, ctypes.c_char_p
        library.scDeleteCamera.argtypes = library.scIsConnected.argtypes = (ctypes.c_void_p,)
        library.scIsConnected.restype = ctypes.c_bool
        self._camera = library.scCreateCamera(*SIZE, 30)
        if not self._camera:
            raise ScreenError("Another copy of Rybbon is using the camera here.")
        self.send(bytes(3 * SIZE[0] * SIZE[1]))  # black, until the first picture

    def used(self):
        """Whether a program has the camera open."""
        return self._library.scIsConnected(self._camera)

    def send(self, pixels):
        self._library.scSendFrame(self._camera, pixels)

    def close(self):
        """Stop. It stays on the lists, so that programs find it again."""
        self._library.scDeleteCamera(self._camera)
