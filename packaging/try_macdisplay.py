"""Give this Mac an extra screen, look at it, and take it away again, on every side of the main one.

As in the app: that runs on the main thread, and this happens on another. macOS only tells an app that runs
which screens there are.
"""

import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

import AppKit
from Foundation import NSDate

sys.path.insert(0, str(Path(__file__).parent.parent))
from sidestep.backends import macdisplay, macscreen
from sidestep.backends.macos import MacBackend


def look():
    print(platform.mac_ver()[0], platform.machine())
    mac = MacBackend()
    before = mac.screens()
    print("before:", before)
    for side in ("left", "right", "up", "down"):
        size = (1920, 1080) if side == "left" else (2560, 1600)
        begun = time.monotonic()
        area = macdisplay.turn_on(size, side)
        assert macdisplay._stay_up(True), "the lid has to stay open"
        print(f"{side}: {area} after {time.monotonic() - begun:.2f} s, now {mac.screens()}")
        main, extra = mac.screens()
        assert extra == area and area[2:] == size and main[:2] == (0, 0)
        assert {"left": area[0] == -size[0], "right": area[0] == main[2], "up": area[1] == -size[1], "down": area[1] == main[3]}[side]
        middle = area[0] + size[0] // 2, area[1] + size[1] // 2
        mac.move(*middle)
        time.sleep(.3)
        print("the cursor should be at", middle, "and is at", mac.cursor())
        assert abs(mac.cursor()[0] - middle[0]) < 2 and abs(mac.cursor()[1] - middle[1]) < 2
        camera = macscreen.Camera(size[0], area[:2], ("h264",))
        end, got = time.monotonic() + 2, 0
        while time.monotonic() < end:
            got += len(camera.take(.5) or [])
        print("filmed", camera.area, got)
        camera.close()
        assert got
        begun = time.monotonic()
        macdisplay.turn_off()
        while len(mac.screens()) > 1:
            assert time.monotonic() - begun < 5, f"still there: {mac.screens()}"
            time.sleep(.05)
        print(f"gone after {time.monotonic() - begun:.2f} s: {mac.screens()}")
    macdisplay.let_sleep()
    assert macdisplay._stay_up(False)
    macdisplay.turn_on((1920, 1080), "left")
    print("ALL GOOD")  # and it ends while there is one


def run():
    try:
        look()
        code = 0
    except BaseException:
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    os._exit(code)


app = AppKit.NSApplication.sharedApplication()
app.setActivationPolicy_(1)
app.finishLaunching()
threading.Thread(target=run, daemon=True).start()
while True:
    event = app.nextEventMatchingMask_untilDate_inMode_dequeue_(2 ** 64 - 1, NSDate.dateWithTimeIntervalSinceNow_(.1), "kCFRunLoopDefaultMode", True)
    if event:
        app.sendEvent_(event)
