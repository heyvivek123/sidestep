"""Give this Mac an extra screen, look at it, and take it away again."""

import platform
import sys
import threading
import time
from pathlib import Path

import objc
from Foundation import NSDate, NSRunLoop

sys.path.insert(0, str(Path(__file__).parent.parent))
from sidestep.backends import macdisplay, macscreen
from sidestep.backends.macos import MacBackend

print(platform.mac_ver()[0], platform.machine())
mac = MacBackend()
print("before:", mac.screens())


def gone(seconds):
    begun = time.monotonic()
    while macdisplay._active() and len(mac.screens()) > 1:
        if time.monotonic() - begun > seconds:
            return None
        time.sleep(.05)
    return round(time.monotonic() - begun, 2)


def off(name):
    print(name, "counts", macdisplay._screen.retainCount())
    begun = time.monotonic()
    macdisplay.turn_off()
    print(name, "off took", round(time.monotonic() - begun, 2), "then", gone(3), mac.screens())
    if len(mac.screens()) > 1:
        objc.recycleAutoreleasePool()
        print(name, "with a fresh pool:", gone(3))
    if len(mac.screens()) > 1:
        for _ in range(20):
            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.1))
        print(name, "with a run loop:", gone(3), mac.screens())


def on(name, size, side):
    begun = time.monotonic()
    area = macdisplay.turn_on(size, side)
    print(name, area, "after", round(time.monotonic() - begun, 2), mac.screens())
    return area


on("plain", (1920, 1080), "left")
off("plain")
area = on("filmed", (1920, 1080), "left")
mac.move(area[0] + 960, area[1] + 540)
time.sleep(.3)
print("the cursor is at", mac.cursor())
camera = macscreen.Camera(1920, area[:2], ("h264",))
end, got = time.monotonic() + 2, 0
while time.monotonic() < end:
    got += len(camera.take(.5) or [])
print("filming", camera.area, camera._size, got)
camera.close()
off("filmed")


def beside():
    for side in ("right", "up", "down"):
        on(side, (2560, 1600), side)
        off(side)


thread = threading.Thread(target=beside)
thread.start()
while thread.is_alive():
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.1))
