"""Use this computer as a second screen of itself: Rybbon runs twice, and one shows the extra screen of the other.

On a Mac, which has no extra screen, the whole screen stands in for that.
"""

import base64
import io
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageGrab

sys.path.insert(0, str(Path(__file__).parent.parent))
import sidestep.__main__ as rybbon
from sidestep import backends
from sidestep.config import Config
from sidestep.engine import Engine

windows = sys.platform == "win32"
root = Path(tempfile.mkdtemp())


def config(name, **settings):
    (root / name).mkdir()
    made = Config(root / name)
    made.data.update(name=name, **settings)
    return made


def wait(check, what, seconds=20):
    end = time.monotonic() + seconds
    while not (value := check()):
        assert time.monotonic() < end, what
        time.sleep(.1)
    return value


def show(name, width=1100):
    """Print a picture of the screen, in lines that can be put together again."""
    if windows:
        image = ImageGrab.grab()
    else:
        subprocess.run(["screencapture", "-x", str(root / "s.png")], check=True)
        image = Image.open(root / "s.png")
    image = image.convert("RGB")
    out, small = io.BytesIO(), image.copy()
    small.thumbnail((width, width))
    small.save(out, "WEBP", quality=60)
    text = base64.b64encode(out.getvalue()).decode()
    for i in range(0, len(text), 4000):
        print(f"PICTURE {name} {text[i:i + 4000]}")
    return image


class Whole:
    """For a Mac."""
    def __init__(self, backend): self.backend, self.on = backend, False
    def installed(self): return True
    def turn_on(self, size, side, scale):
        print("asked for", size, side, scale)
        self.on = True
        return self.area()
    def turn_off(self): self.on = False
    def area(self): return tuple(self.backend.screen()) if self.on else None


def drive(app):
    problem = []
    host = Engine(config("Host", role="host", port=25940), backends.load())
    try:
        host.start()
        guest = app.engine
        host.do("start_pairing", {})
        guest.do("pair", {"address": "127.0.0.1", "port": 25940, "code": host.do("state", {})["code"]})
        wait(lambda: guest.do("state", {})["desk"], "not connected")
        wait(lambda: app.window and app.panel, "no window")
        time.sleep(3)
        second, mac = host.role.second, guest.config["id"]
        second.extra = second.extra or Whole(host.backend)
        before = host.backend.screen()
        app.hide()  # as it mostly is
        time.sleep(1)
        turn = lambda on: host.do("set_second_screen", {"id": mac, "on": on})
        if windows:
            from sidestep.backends import windisplay
            windisplay.ask = lambda what: windisplay.install() is None  # there is nobody to ask
        begun = time.monotonic()
        turn(True)
        wait(lambda: second.status == "on", "never on", 40)
        print(f"On after {time.monotonic() - begun:.1f} s: {second.area}, before {before}, now {host.backend.screen()}")
        if windows:
            area = second.area
            path = windisplay._path()
            print("scale", windisplay.struct.unpack("<3i", bytes((h := windisplay._header(-3, path, 3), windisplay._user().DisplayConfigGetDeviceInfo(h))[0])[20:]))
            subprocess.Popen(["notepad"])
            time.sleep(2)
            import ctypes
            window = ctypes.windll.user32.FindWindowW("Notepad", None)
            ctypes.windll.user32.MoveWindow(window, area[0] + 300, area[1] + 200, 1200, 800, True)
            host.backend.warp(area[0] + 900, area[1] + 500)
        watch = wait(lambda: guest.screens.watches.get(("display", host.config["id"])), "nobody looks")
        wait(lambda: watch.status == "live", "no picture")
        time.sleep(5)
        print("cursor", watch.cursor, "pictures", watch.count, "codec", {p[2]["codec"] for p in watch.packets})
        show("on")
        turn(False)
        wait(lambda: not app.second and second.status == "off", "the window is still there")
        time.sleep(2)
        assert host.backend.screen() == before, host.backend.screen()
        show("off")
        # Once more, and then the window is closed by hand.
        turn(True)
        wait(lambda: second.status == "on", "not on again", 40)
        wait(lambda: app.second, "no window").destroy()
        wait(lambda: second.status == "off", "still on")
        time.sleep(1)
        assert host.backend.screen() == before
        # And when Rybbon ends while it is on.
        turn(True)
        wait(lambda: second.status == "on", "not on a third time", 40)
        host.stop()
        host = None
        time.sleep(1)
        assert app.engine.backend.screen() == before
        if windows:
            windisplay.remove()
            assert not windisplay.installed()
        print("ALL GOOD")
    except BaseException as e:
        import traceback
        traceback.print_exc()
        problem.append(e)
    finally:
        if host:
            print("notice", host.role.notice)
            host.stop()
        threading.Timer(10, lambda: rybbon.os._exit(1 if problem else 0)).start()
        app.quit()
        time.sleep(3)
        rybbon.os._exit(1 if problem else 0)


rybbon.webbrowser.open = lambda url: print("no window, but", url)
app = rybbon.App(config("Guest", role="guest", port=25941))
threading.Thread(target=drive, args=(app,), daemon=True).start()


class Arguments:
    hidden = browser = no_window = False


app.run(Arguments)
time.sleep(12)
