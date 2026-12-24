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
    """What the Mac shows now, or None. Windows has a test of its own for this."""
    if sys.platform != "darwin":
        return None
    path = Path(tempfile.gettempdir()) / "screen.png"
    subprocess.run(["screencapture", "-x", path], check=False)
    return Image.open(path).convert("RGB") if path.exists() else None


def call(url, path, body=None, **args):
    data = body if body is not None else json.dumps(args).encode() if path != "state" else None
    request = urllib.request.Request(url + path, data=data)
    try:
        return json.load(urllib.request.urlopen(request, timeout=30))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path}: {e.read().decode()}")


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
    shots = [screen()]
    for url in (host, guest):
        call(url, "do/show_light")
        begun = time.time()
        while time.time() - begun < 3:
            shots.append(screen()) if len(shots) < 12 and shots[0] else time.sleep(.1)
    if shots[0]:  # pictures can only be looked at in the log
        sheet = Image.new("RGB", (400 * 4, 300 * 3))
        for n, shot in enumerate(shots[:12]):
            sheet.paste(shot.resize((400, 300)), (n % 4 * 400, n // 4 * 300))
        data = io.BytesIO()
        sheet.save(data, "JPEG", quality=60)
        text = base64.b64encode(data.getvalue()).decode()
        for n in range(0, len(text), 4000):
            print("SHOT " + text[n:n + 4000])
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
    for home, env, process in copies:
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
