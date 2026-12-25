"""Give this Mac an extra screen, look at it, and take it away again."""

import platform
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from sidestep.backends import macdisplay, macscreen
from sidestep.backends.macos import MacBackend

print(platform.mac_ver()[0], platform.machine())
mac = MacBackend()
before = mac.screen()
for side in ("left", "right", "up", "down"):
    begun = time.monotonic()
    area = macdisplay.turn_on((1920, 1080), side)
    print(f"{side}: {area} after {time.monotonic() - begun:.2f} s; the desktop was {before} and is {mac.screen()}")
    if side == "left":
        middle = area[0] + 960, area[1] + 540
        mac.move(*middle)
        time.sleep(.3)
        print("the cursor should be at", middle, "and is at", mac.cursor())
        camera = macscreen.Camera(1920, area[:2], ("h264",))
        print("filming", camera.area, camera._size)
        end, got, large = time.monotonic() + 3, 0, 0
        while time.monotonic() < end:
            for packet in camera.take(.5) or []:
                got, large = got + 1, max(large, len(packet.data))
        print(got, "video frames, the largest", large, "bytes")
        camera.close()
    begun = time.monotonic()
    macdisplay.turn_off()
    print(f"gone after {time.monotonic() - begun:.2f} s: {mac.screen()}")
    assert not macdisplay.area() and mac.screen() == before
    time.sleep(1)
# As the app does it, away from the main thread, with one kept until the end.
threading.Thread(target=lambda: print("from a thread:", macdisplay.turn_on((2560, 1600), "left"))).start()
time.sleep(4)
print("ends while it is on")
