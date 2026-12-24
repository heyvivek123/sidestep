# PyInstaller recipe for the macOS app and the Windows program folder.
import re
import sys
from pathlib import Path

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "(.+)"', (root / "sidestep/__init__.py").read_text()).group(1)
mac = sys.platform == "darwin"

a = Analysis(
    [str(root / "packaging/launch.py")],
    pathex=[str(root)],
    datas=[(str(root / "sidestep/ui"), "sidestep/ui")]
    + ([] if mac else [(str(root / "sidestep/backends/camera"), "sidestep/backends/camera")]),
    hiddenimports=["_cffi_backend", "_miniaudio", *(
        ["sidestep.backends.macos", "sidestep.backends.mactap", "sidestep.backends.macscreen", "sidestep.backends.macwebcam"] if mac
        else ["sidestep.backends.windows", "sidestep.backends.volume", "sidestep.backends.winloop", "sidestep.backends.winscreen", "sidestep.backends.wincam", "pystray._win32"])],
    excludes=["tkinter", "test"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, exclude_binaries=True, name="Sidestep", console=False,
    icon=str(root / "packaging" / ("icon.icns" if mac else "icon.ico")),
)
files = COLLECT(exe, a.binaries, a.datas, name="Sidestep")
if mac:
    app = BUNDLE(
        files, name="Sidestep.app", icon=str(root / "packaging/icon.icns"),
        bundle_identifier="com.sidestep.app", version=version,
        info_plist={
            "LSMinimumSystemVersion": "11.0",
            "NSLocalNetworkUsageDescription": "Sidestep connects to your other computers on this network.",
            "NSDownloadsFolderUsageDescription": "Files sent from your other computers are saved in Downloads.",
            "NSMicrophoneUsageDescription": "Lets you use this Mac's microphone on your other computers.",
            "NSCameraUsageDescription": "Lets you use this Mac's camera on your other computers.",
            "NSAudioCaptureUsageDescription": "Lets you hear this Mac's sound on your other computers.",
            # The window shows a page served by the app itself on this computer.
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True, "NSAllowsArbitraryLoadsInWebContent": True},
        },
    )
