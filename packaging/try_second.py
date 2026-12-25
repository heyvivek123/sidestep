"""Use this computer as a second screen of itself: Rybbon runs twice, and one shows the extra screen of the other.

The guest shows the one of the host, or with "back" the other way round.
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

windows, BACK = sys.platform == "win32", "back" in sys.argv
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


def drive(app):
    """The app shows the extra screen of the other one."""
    problem = []
    other = Engine(config("Other", role="guest" if BACK else "host", port=25940), backends.load())
    host, guest = (app.engine, other) if BACK else (other, app.engine)
    try:
        other.start()
        time.sleep(1)
        host.do("start_pairing", {})
        guest.do("pair", {"address": "127.0.0.1", "port": host.config["port"], "code": host.do("state", {})["code"]})
        wait(lambda: guest.do("state", {})["desk"], "not connected")
        wait(lambda: app.window and app.panel, "no window")
        time.sleep(2)
        second, shower, lender = host.role.second, app.engine.config["id"], other.role.second
        # They share one mouse here, so nobody takes it from the other.
        host.backend.grab, host.backend.ungrab, host.backend.still_grabbed = lambda emit: True, lambda: None, lambda: True
        before = other.backend.screen()
        app.hide()  # as it mostly is
        time.sleep(1)
        turn = lambda on: host.do("set_second_screen", {"id": shower, "on": on})
        if windows:
            from sidestep.backends import windisplay
            windisplay.ask = lambda what: windisplay.install() is None  # there is nobody to ask
            if BACK:
                windisplay.install()  # a guest cannot ask for it
        wait(lambda: host.do("state", {})["second"]["lenders"] if BACK else second.extra, "no extra screen")
        begun = time.monotonic()
        turn(True)
        wait(lambda: second.status == "on", "never on", 40)
        print(f"On after {time.monotonic() - begun:.1f} s: {lender.area}, before {before}, now {other.backend.screens()}")
        area = lender.area
        if windows:
            path = windisplay._path()
            print("scale", windisplay.struct.unpack("<3i", bytes((h := windisplay._header(-3, path, 3), windisplay._user().DisplayConfigGetDeviceInfo(h))[0])[20:]))
            subprocess.Popen(["notepad"])
            time.sleep(2)
            import ctypes
            window = ctypes.windll.user32.FindWindowW("Notepad", None)
            ctypes.windll.user32.MoveWindow(window, area[0] + 300, area[1] + 200, 1200, 800, True)
        if BACK:
            link = host.role.active
            print("the cursor of the guest is at", other.backend.cursor(), "as", (host.role.x, host.role.y), "on", link and link.parts)
        other.backend.warp(area[0] + area[2] * .4, area[1] + area[3] * .5)
        watch = wait(lambda: app.engine.screens.watches.get(("display", other.config["id"])), "nobody looks")
        wait(lambda: watch.status == "live", "no picture")
        time.sleep(2)
        show("on")
        time.sleep(3)
        print("cursor", watch.cursor, "pictures", watch.count, "codec", {p[2]["codec"] for p in watch.packets}, "size", {(p[2].get("width"), p[2].get("height")) for p in watch.packets})
        gone = lambda: other.backend.screen() == before
        begun = time.monotonic()
        turn(False)
        wait(lambda: not app.second and second.status == "off", "the window is still there")
        wait(gone, f"the desktop is {other.backend.screens()}")
        print(f"Off after {time.monotonic() - begun:.1f} s")
        time.sleep(1)
        show("off")
        # Once more, and then the window is closed by hand.
        turn(True)
        wait(lambda: second.status == "on", "not on again", 40)
        wait(lambda: app.second, "no window").destroy()
        wait(lambda: second.status == "off", "still on")
        wait(gone, f"the desktop is {other.backend.screens()}")
        # And when Rybbon ends while it is on.
        turn(True)
        wait(lambda: second.status == "on", "not on a third time", 40)
        other.stop()
        other = None
        wait(lambda: app.engine.backend.screen() == before, f"the desktop is {app.engine.backend.screens()}")
        if windows:
            windisplay.remove()
            assert not windisplay.installed()
        print("ALL GOOD")
    except BaseException as e:
        import traceback
        traceback.print_exc()
        problem.append(e)
    finally:
        print("notice", getattr(host.role, "notice", None))
        if other:
            other.stop()
        threading.Timer(10, lambda: rybbon.os._exit(1 if problem else 0)).start()
        app.quit()
        time.sleep(3)
        rybbon.os._exit(1 if problem else 0)


rybbon.webbrowser.open = lambda url: print("no window, but", url)
app = rybbon.App(config("App", role="host" if BACK else "guest", port=25941))
threading.Thread(target=drive, args=(app,), daemon=True).start()


class Arguments:
    hidden = browser = no_window = False


app.run(Arguments)
time.sleep(12)
