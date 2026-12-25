"""Nothing may pile up in an app that runs all day."""

import ctypes
import gc
import io
import subprocess
import sys
import threading
import time
from collections import deque
from types import SimpleNamespace

import pytest

from sidestep import audio, backends, video
from sidestep.copied import SMALL, Copied
from sidestep.screens import KEPT, Screens, Watch

both = pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="for Windows and macOS")
mac = pytest.mark.skipif(sys.platform != "darwin", reason="for macOS")


def used():
    """Megabytes of memory that are this program's own."""
    gc.collect()
    if sys.platform == "darwin":
        lib = ctypes.CDLL(None)
        about = (ctypes.c_uint64 * 40)()  # rusage_info_v2, after a uuid of 16 bytes
        import os
        assert lib.proc_pid_rusage(os.getpid(), 2, about) == 0
        return about[2 + 7] / 1e6  # ri_phys_footprint
    from ctypes import wintypes as w

    class Counters(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("faults", w.DWORD), *((f"m{i}", ctypes.c_size_t) for i in range(8)), ("own", ctypes.c_size_t)]
    now = Counters(ctypes.sizeof(Counters))
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
    assert kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(now), now.size)
    return now.own / 1e6


def settled():
    """The same, once macOS and Windows have taken back what they only take back after a while. What leaks stays."""
    least = used()
    for _ in range(8):
        time.sleep(.25)
        least = min(least, used())
    return least


def growth(do, before, times):
    """What each time adds, in megabytes. The system may keep something once, but what leaks does so every round."""
    least = float("inf")
    for _ in range(3):
        least = min(least, _growth(do, before, times))
        if least < .5:
            break
    return least


def _growth(do, before, times):
    """One round, on one thread that stays, as in the app."""
    found = []

    def run():
        for _ in range(before):
            do()
        start = settled()
        middle = None
        for i in range(times):
            do()
            if i + 1 == times // 2:
                middle = settled()
        found.extend((start, middle, settled()))
    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    start, middle, end = found
    print(f"{start:.1f} MB, then {middle:.1f}, then {end:.1f}")
    return (end - middle) / (times - times // 2)  # the first half may still fill things that are kept


def test_only_a_film_is_kept_for_a_late_window():
    screens = Screens(SimpleNamespace(config={"id": "here"}))
    watch = Watch("screen", "there", 800)
    for _ in range(5):
        screens._got(watch, b"jpeg")
    assert [data for _, data, _ in watch.packets] == [b"jpeg"] and watch.count == 5
    for _ in range(KEPT * 2):
        screens._got(watch, b"video", {"codec": "h264"})
    assert len(watch.packets) == KEPT


@both
@pytest.mark.parametrize("formats", [(), ("h264",), video.CODECS])
def test_looking_at_the_screen_again_and_again(formats):
    if sys.platform == "win32":
        from sidestep.backends.winscreen import Camera
    else:
        import Quartz
        from sidestep.backends.macscreen import Camera
        if not Quartz.CGPreflightScreenCaptureAccess():
            pytest.skip("may not look at the screen here")
    seen = deque(maxlen=1)

    def look():
        camera, end = Camera(1280, None, formats), time.monotonic() + 3
        try:
            while time.monotonic() < end and not (got := camera.take(.2)):
                pass
            seen.append(got)
        finally:
            camera.close()
    assert growth(look, 4, 16) < 1.5
    assert seen[0]


@mac
def test_an_encoder_is_let_go():
    import Quartz
    from sidestep.backends.macvideo import Encoder
    core = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    core.CFRetain.argtypes = core.CFRelease.argtypes = core.CFGetRetainCount.argtypes = [ctypes.c_void_p]
    core.CFRetain.restype, core.CFRelease.restype, core.CFGetRetainCount.restype = ctypes.c_void_p, None, ctypes.c_long
    code, picture = Quartz.CVPixelBufferCreate(None, 1280, 720, int.from_bytes(b"420v", "big"), {"IOSurfaceProperties": {}}, None)
    assert not code
    encoder = Encoder((1280, 720), "h264")
    assert encoder.add(picture, True)
    session = encoder._session.pointerAsInteger
    core.CFRetain(session)  # so that it is still there to ask
    print("held by", core.CFGetRetainCount(session))
    encoder.close()
    left = core.CFGetRetainCount(session)
    core.CFRelease(session)
    assert left == 1, "somebody still has it, or it was let go twice"


@mac
def test_asking_macos_all_day():
    from sidestep.backends.macos import MacBackend
    from AppKit import NSPasteboard, NSPasteboardTypeString
    NSPasteboard.generalPasteboard().clearContents()
    NSPasteboard.generalPasteboard().setString_forType_("words " * 1000, NSPasteboardTypeString)

    def ask(plain=False):
        for name in ("clipboard_token", "clipboard_is_secret", "get_clipboard", "locked", "cursor", "full_screen"):
            method = getattr(MacBackend, name)
            (method.__wrapped__ if plain else method)(None)
    print("without letting go:", growth(lambda: ask(True), 100, 600) * 1000, "KB each time")
    each = growth(ask, 100, 600) * 1000
    print("now:", each, "KB each time")
    assert each < 1


@both
def test_asking_the_system_all_day():
    """What runs every second or so for as long as the app does, also while nobody uses it."""
    backend = backends.load()
    asks = {"cursor": backend.cursor, "screen": backend.screen, "clipboard": backend.clipboard_token, "locked": backend.locked,
            "earphones": audio.earphones, "sound devices": audio.devices, "battery": backend.battery}
    for name, ask in asks.items():
        times = 40 if name in ("sound devices", "battery") else 600
        begun = time.process_time()
        for _ in range(20):
            ask()
        spent = (time.process_time() - begun) / 20 * 1000
        each = growth(ask, times // 4, times) * 1000
        print(f"{name}: {spent:.2f} ms and {each:.2f} KB each time")
        assert each < (20 if times == 40 else 1), name


def test_the_list_of_copied_pictures_is_small():
    from PIL import Image
    copied, sizes = Copied(), [(2560, 1600), (300, 200)]
    for size in sizes:
        out = io.BytesIO()
        Image.effect_noise(size, 40).convert("RGB").save(out, "PNG")
        copied.add(("image", out.getvalue()), "here")
    copied.add(("text", "words"), "here")
    text, little, big = copied.all
    shown = Image.open(io.BytesIO(copied.preview(big["id"])))
    assert shown.size == (720, 450) and shown.width <= SMALL[0]
    assert copied.preview(big["id"]) is copied.preview(big["id"]), "it is made only once"
    assert copied.preview(little["id"]) == little["clip"][1]
    assert Image.open(io.BytesIO(copied.find(big["id"])[1])).size == (2560, 1600), "what is copied again stays whole"
    assert copied.preview(text["id"]) is None and copied.preview(99) is None
    broken = Copied()
    broken.add(("image", b"no picture"), "here")
    assert broken.preview(1) == b"no picture"
