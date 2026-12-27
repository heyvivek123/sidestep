# PyInstaller recipe for the macOS app and the Windows program folder.
import re
import subprocess
import sys
from pathlib import Path

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "(.+)"', (root / "sidestep/__init__.py").read_text()).group(1)
mac = sys.platform == "darwin"
if mac:
    # The icon as macOS 26 and later want it. Older ones use icon.icns.
    made = root / "build/icon"
    made.mkdir(parents=True, exist_ok=True)
    subprocess.run(["xcrun", "actool", str(root / "packaging/Rybbon.icon"), "--compile", str(made), "--app-icon", "Rybbon",
                    "--platform", "macosx", "--target-device", "mac", "--minimum-deployment-target", "26.0",
                    "--output-partial-info-plist", str(made / "icon.plist"), "--output-format", "human-readable-text",
                    "--notices", "--warnings", "--errors"], check=True)
else:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

    # The name in the Task Manager, the notification area and the list of programs that start with Windows.
    numbers = (*map(int, version.split(".")), 0)
    details = VSVersionInfo(FixedFileInfo(numbers, numbers), [
        StringFileInfo([StringTable("040904B0", [StringStruct(*pair) for pair in {
            "FileDescription": "Rybbon", "ProductName": "Rybbon", "FileVersion": version, "ProductVersion": version}.items()])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])

a = Analysis(
    [str(root / "packaging/launch.py")],
    pathex=[str(root)],
    datas=[(str(root / "sidestep/ui"), "sidestep/ui")]
    + ([(str(root / "packaging/en.lproj"), "en.lproj"), (str(made / "Assets.car"), ".")] if mac else [(str(root / "sidestep/backends" / part), "sidestep/backends/" + part) for part in ("camera", "display", "cable")]),
    hiddenimports=["_cffi_backend", "_miniaudio", *(
        ["sidestep.backends.macos", "sidestep.backends.mactap", "sidestep.backends.macscreen", "sidestep.backends.macwebcam"] if mac
        else ["sidestep.backends.windows", "sidestep.backends.volume", "sidestep.backends.winloop", "sidestep.backends.winscreen", "sidestep.backends.wincam", "sidestep.backends.windisplay", "sidestep.backends.wincable", "pystray._win32"])],
    excludes=["tkinter", "test", "av", "numpy"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, exclude_binaries=True, name="Sidestep", console=False, version=None if mac else details,
    icon=str(root / "packaging" / ("icon.icns" if mac else "icon.ico")),
)
files = COLLECT(exe, a.binaries, a.datas, name="Sidestep")
if mac:
    app = BUNDLE(
        files, name="Sidestep.app", icon=str(root / "packaging/icon.icns"),
        bundle_identifier="com.sidestep.app", version=version,
        info_plist={
            "LSMinimumSystemVersion": "11.0",
            # The file keeps its name from before 0.14, which is where older copies look for an update. The Finder
            # shows the one in en.lproj instead, as long as CFBundleDisplayName is the name of the file.
            "LSHasLocalizedDisplayName": True,
            "CFBundleDevelopmentRegion": "en",
            "CFBundleDisplayName": "Sidestep",
            "CFBundleName": "Rybbon",
            "CFBundleIconName": "Rybbon",
            "NSLocalNetworkUsageDescription": "Rybbon connects to your other computers on this network.",
            "NSDownloadsFolderUsageDescription": "Files sent from your other computers are saved in Downloads.",
            "NSMicrophoneUsageDescription": "Lets you use this Mac's microphone on your other computers.",
            "NSCameraUsageDescription": "Lets you use this Mac's camera on your other computers.",
            "NSAudioCaptureUsageDescription": "Lets you hear this Mac's sound on your other computers.",
            # The window shows a page served by the app itself on this computer.
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True, "NSAllowsArbitraryLoadsInWebContent": True},
        },
    )
