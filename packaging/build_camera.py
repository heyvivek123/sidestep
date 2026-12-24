"""Build the camera that programs on Windows see, from Softcam (MIT licence), under our own name.

It ends up in sidestep/backends/camera/, from where the app and its installer take it.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = "https://github.com/tshino/softcam"
COMMIT = "35349254167528884873e41c0b7e6b1939c74d26"
TARGET = Path(__file__).resolve().parent.parent / "sidestep/backends/camera"
# Our own names and number, so that it never meets another copy of Softcam.
CHANGES = {
    "src/softcam/softcam.cpp": [
        ('L"DirectShow Softcam"', 'L"Sidestep Camera"'),
        ("{AEF3B972-5FA5-4647-9571-358EB472BC9E}", "{5B1D2C7E-93A4-4E0B-8C56-2F7A61D0E9B3}"),
        ("0xaef3b972, 0x5fa5, 0x4647, 0x95, 0x71, 0x35, 0x8e, 0xb4, 0x72, 0xbc, 0x9e",
         "0x5b1d2c7e, 0x93a4, 0x4e0b, 0x8c, 0x56, 0x2f, 0x7a, 0x61, 0xd0, 0xe9, 0xb3")],
    "src/softcamcore/FrameBuffer.cpp": [
        ('"DirectShow Softcam/NamedMutex"', '"Sidestep Camera/NamedMutex"'),
        ('"DirectShow Softcam/SharedMemory"', '"Sidestep Camera/SharedMemory"')],
}
FLAGS = ("/nologo /LD /MT /O2 /Gy /MP /EHsc /std:c++17 /permissive- /DWIN32 /DNDEBUG /DUNICODE /D_UNICODE "
         "/D_CRT_SECURE_NO_WARNINGS /I src /I src\\softcam /I src\\baseclasses /Foobjects\\ /Fesidestep-camera.dll")
LIBRARIES = "winmm.lib user32.lib gdi32.lib advapi32.lib ole32.lib oleaut32.lib uuid.lib strmiids.lib"


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        source = Path(folder)
        git = lambda *args: subprocess.run(["git", "-C", folder, *args], check=True)
        git("init", "-q")
        git("fetch", "-q", "--depth", "1", SOURCE, COMMIT)
        git("checkout", "-q", "FETCH_HEAD")
        for name, changes in CHANGES.items():
            text = (source / name).read_text("utf-8")
            for old, new in changes:
                assert text.count(old) == 1, old
                text = text.replace(old, new)
            (source / name).write_text(text, "utf-8")
        (source / "objects").mkdir()
        finder = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        studio = subprocess.run([str(finder), "-latest", "-products", "*", "-property", "installationPath"],
                                check=True, capture_output=True, text=True).stdout.strip()
        (source / "build.cmd").write_text(
            f'@call "{studio}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n@cd /d "{folder}"\n'
            f"cl {FLAGS} src\\baseclasses\\*.cpp src\\softcamcore\\*.cpp src\\softcam\\*.cpp "
            f"/link /DEF:src\\softcam\\softcam.def {LIBRARIES}\n")
        subprocess.run(["cmd", "/c", str(source / "build.cmd")], check=True)
        TARGET.mkdir(exist_ok=True)
        shutil.copy(source / "sidestep-camera.dll", TARGET)
        shutil.copy(source / "LICENSE", TARGET / "softcam-LICENSE.txt")
        print("Built", TARGET / "sidestep-camera.dll", (TARGET / "sidestep-camera.dll").stat().st_size, "bytes")


if __name__ == "__main__":
    sys.exit(main())
