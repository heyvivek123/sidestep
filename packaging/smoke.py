"""Starts two copies of a built app, pairs them and sends a file between them.

Usage: python packaging/smoke.py <path to the program>
"""

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

program = sys.argv[1]
root = Path(tempfile.mkdtemp())


def start(name, *args):
    home = root / name
    home.mkdir()
    (home / "config.json").write_text(json.dumps({"port": 25900, "name": name}))
    env = {**os.environ, "SIDESTEP_HOME": str(home)}
    return home, env, subprocess.Popen([program, *args], env=env)


def address(home):
    for _ in range(300):
        try:
            return (home / "address").read_text()
        except OSError:
            time.sleep(0.1)
    raise SystemExit(f"{home.name} did not start")


def screen():
    """What this computer shows now, or None."""
    if sys.platform == "win32":
        from PIL import ImageGrab
        return ImageGrab.grab(include_layered_windows=True).convert("RGB")
    path = Path(tempfile.gettempdir()) / "screen.png"
    subprocess.run(["screencapture", "-x", path], check=False)
    return Image.open(path).convert("RGB") if path.exists() else None


def show(name, shots, columns=1, width=1000):
    """Put pictures in the log, the one place where they can be looked at afterwards."""
    shots = [shot.resize((width // columns, shot.height * width // columns // shot.width)) for shot in shots if shot]
    if not shots:
        return
    w, h = shots[0].size
    sheet = Image.new("RGB", (w * columns, h * -(-len(shots) // columns)))
    for n, shot in enumerate(shots):
        sheet.paste(shot, (n % columns * w, n // columns * h))
    data = io.BytesIO()
    sheet.save(data, "JPEG", quality=60)
    text = base64.b64encode(data.getvalue()).decode()
    for n in range(0, len(text), 4000):
        print(f"SHOT {name} {text[n:n + 4000]}")


def call(url, path, body=None, **args):
    data = body if body is not None else json.dumps(args).encode() if path != "state" else None
    request = urllib.request.Request(url + path, data=data)
    try:
        return json.load(urllib.request.urlopen(request, timeout=30))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path}: {e.read().decode()}")


if sys.platform == "win32":
    assert list(Path(program).parent.rglob("sidestep-camera.dll")), "the camera is missing from the app"
copies = [start("host"), start("guest", "--hidden")]
try:
    host, guest = (address(home) for home, _, _ in copies)
    call(host, "do/set_role", role="host")
    call(guest, "do/set_role", role="guest")
    call(host, "do/start_pairing")
    call(guest, "do/pair", address="127.0.0.1", code=call(host, "state")["code"])
    for _ in range(100):
        devices = call(host, "state")["devices"]
        if devices and devices[0]["online"]:
            break
        time.sleep(0.1)
    else:
        raise SystemExit("the guest never connected")
    call(host, f"send?to={devices[0]['id']}&name=smoke-test.txt", body=b"hello")
    received = Path.home() / "Downloads" / "smoke-test.txt"
    assert received.read_bytes() == b"hello"
    received.unlink()
    # Without a virtual cable this must say so, which shows that sound works in the built app.
    call(host, "do/set_sound", name="mic", changes={"on": True})
    for _ in range(100):
        mic = call(host, "state")["sound"]["mic"]
        if mic["status"] == "driver":
            break
        time.sleep(0.1)
    else:
        raise SystemExit(f"unexpected microphone status: {mic}")
    call(host, "do/set_sound", name="mic", changes={"on": False})
    time.sleep(5)  # long enough for a window or tray problem to show up

    for mode in ("dark", "system", "light"):
        call(host, "do/set_setting", key="appearance", value=mode)

    # Opening the app again must hand over to the running copy.
    for home, env, process in copies:
        subprocess.run([program], env=env, timeout=30, check=True)
        time.sleep(1)
        assert process.poll() is None, f"{home.name} stopped"

    # Cmd+Q on a Mac, and Quit in the Dock, only close the window.
    if sys.platform == "darwin":
        from AppKit import NSRunningApplication
        for (home, _, process), url in zip(copies, (host, guest)):
            NSRunningApplication.runningApplicationWithProcessIdentifier_(process.pid).terminate()
            time.sleep(2)
            assert process.poll() is None, f"{home.name} ended"
            assert call(url, "state")["role"]
            NSRunningApplication.currentApplication()  # refreshes what is known about the others
            call(url, "show")
        assert call(host, "state")["devices"][0]["online"], "the connection was lost"
        print("Stays on after Cmd+Q")

    # A closed window gives its memory back after a while, and must return when asked.
    def opened(home):
        return (home / "sidestep.log").read_text("utf-8").count("Window opened")

    # The quick panel opens and closes, and gives its memory back in the meantime.
    def panels(home):
        return (home / "sidestep.log").read_text("utf-8").count("Quick panel opened")

    def panel(count):
        call(guest, "panel", body=b"")
        for _ in range(200):
            if panels(copies[1][0]) >= count:
                return
            time.sleep(0.1)
        raise SystemExit("the quick panel did not open")

    # The light at the edge, as when the cursor crosses.
    shots = []
    for url in (host, guest):
        call(url, "do/show_light")
        begun = time.time()
        while time.time() - begun < 3:
            shots.append(screen()) if len(shots) < 6 else time.sleep(.1)
    show("light", shots, 3, 1200)
    for home, _, _ in copies:
        said = [line for line in (home / "sidestep.log").read_text("utf-8").splitlines() if line.startswith("Edge light")]
        print(home.name, said)
        assert said and ("sides on" in said[0] or "pictures in" in said[0]), "the edge did not light up"

    # A scene, turned on by the computer that is controlled.
    call(guest, "do/use_scene", id="movie")
    now = call(host, "state")
    assert now["scene"] == "movie" and now["sound"]["sound"]["on"] and now["sound"]["sound"]["to"] == now["id"]
    call(guest, "do/use_scene", id=None)
    assert not call(host, "state")["sound"]["sound"]["on"]

    # The screen of the other computer, live in a small window.
    id_ = call(host, "state")["devices"][0]["id"]
    call(host, "watch?id=" + id_, body=b"")
    look = lambda after: urllib.request.urlopen(f"{host}look?of={id_}&after={after}&cursor=&status=&width=1280", timeout=10)
    begun, number, sizes = time.time(), 0, []
    while time.time() - begun < 25 and len(sizes) < 40:
        with look(number) as answer:
            data, about = answer.read(), answer.headers
        if data:
            if not sizes:
                print(f"First picture after {time.time() - begun:.1f} s: {Image.open(io.BytesIO(data)).size}, cursor {about['X-Cursor']}")
                first, begun = data, time.time()
            sizes.append(len(data))
            number = about["X-Number"]
        elif about["X-Status"] == "failed":
            print("Looking failed:", urllib.parse.unquote(about["X-Detail"]))
            time.sleep(1)
        if sizes and time.time() - begun > 6:
            break
    for home, _, _ in copies:
        print(home.name, [line for line in (home / "sidestep.log").read_text("utf-8").splitlines() if "creen" in line or "rror" in line])
    assert sizes, "the other screen was not seen"
    print(f"{len(sizes)} pictures in {time.time() - begun:.1f} s, {sum(sizes) // len(sizes) // 1000} KB each")
    show("peek", [screen(), Image.open(io.BytesIO(first))])
    call(host, "watch", body=b"")
    time.sleep(3)
    show("full", [screen()])
    call(host, "watch", body=b"")
    time.sleep(2)
    if sys.platform == "win32":  # the window itself asked for video
        for _ in range(15):  # it can only once the pictures asked for above have ended
            logs = "".join((home / "sidestep.log").read_text("utf-8") for home, _, _ in copies)
            if "Screen: video of" in logs:
                break
            time.sleep(1)
        print([line for line in logs.splitlines() if line.startswith("Screen:")])
        assert "Screen: video of" in logs, "the window got no video"
    call(host, "watch?close", body=b"")

    panel(1)
    time.sleep(1)
    call(guest, "panel?close", body=b"")
    before = [opened(home) for home, _, _ in copies]
    for url in (host, guest):
        call(url, "hide")
    time.sleep(12)
    for url in (host, guest):
        call(url, "show")
    for _ in range(100):
        if all(opened(home) > n for (home, _, _), n in zip(copies, before)):
            break
        time.sleep(0.1)
    else:
        raise SystemExit("a window did not come back")
    panel(2)
    time.sleep(2)
    print("host state:", call(host, "state"))
    if os.environ.get("SCREENSHOT"):
        subprocess.run(json.loads(os.environ["SCREENSHOT"]), check=False)
    # Cmd+Q in the quick panel ends the app itself, which panel(2) has left open.
    if sys.platform == "darwin":
        import Quartz
        home, _, process = copies[1]
        for down in (True, False):
            key = Quartz.CGEventCreateKeyboardEvent(None, 12, down)  # q
            Quartz.CGEventSetFlags(key, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPostToPid(process.pid, key)
        assert process.wait(20) == 0, f"{home.name} exited with {process.returncode}"
        print("Cmd+Q in the quick panel ends the app")
    for home, env, process in copies[:1] if sys.platform == "darwin" else copies:
        subprocess.run([program, "--quit"], env=env, timeout=30, check=True)
        assert process.wait(20) == 0, f"{home.name} exited with {process.returncode}"
finally:
    for home, _, process in copies:
        log = home / "sidestep.log"
        print(f"--- {home.name} log\n" + (log.read_text("utf-8") if log.exists() else "(none)"))
        if process.poll() is None:
            process.kill()
for log in root.glob("*/sidestep.log"):
    text = log.read_text("utf-8")
    assert "Quick panel:" not in text, "the quick panel failed"
    assert "Traceback" not in text and "No native window" not in text, "the app window failed to open"
    assert "Window opened" in text, "the app window stayed blank"
print("Smoke test passed")
