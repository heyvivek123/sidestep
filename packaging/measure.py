"""Temporary: what opening and closing the screen again and again does to the memory."""
import ctypes, sys, threading, time
from ctypes import wintypes as w
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent.parent / "tests")]
from test_memory import used
from sidestep import video
from sidestep.backends.winscreen import Camera

kernel = ctypes.WinDLL("kernel32"); kernel.GetCurrentProcess.restype = w.HANDLE
kernel.GetProcessHandleCount.argtypes = [w.HANDLE, w.LPDWORD]


def handles():
    n = w.DWORD(); kernel.GetProcessHandleCount(kernel.GetCurrentProcess(), ctypes.byref(n)); return n.value


def look():
    camera, end = Camera(1280, None, video.CODECS), time.monotonic() + 3
    try:
        while time.monotonic() < end and not camera.take(.2):
            pass
    finally:
        camera.close()


def run():
    begun, last, i = time.monotonic(), None, 0
    while time.monotonic() - begun < 75:
        look(); i += 1
        now = used()
        if last is None or abs(now - last) > 2 or i % 20 == 0:
            line = [round(now, 1)]
            if last is not None and now - last > 2:
                for _ in range(12):
                    time.sleep(.25); line.append(round(used(), 1))
            print("LOOK", i, line, handles(), "handles", flush=True)
            now = line[-1]
        last = now
    time.sleep(3)
    print("END", i, round(used(), 1), handles(), flush=True)


import builtins
said = builtins.print
def quiet(*a, **k):
    if not str(a[0]).startswith("Screen: video"): said(*a, **k)
builtins.print = quiet
t = threading.Thread(target=run); t.start(); t.join()
