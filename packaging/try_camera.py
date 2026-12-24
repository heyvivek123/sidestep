"""Uses the camera on a real Windows as other programs do. Needs opencv-python-headless.

Two copies of the engine run here. One pretends to be a Mac, with a camera that sees only orange.
"""

import http.server
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from pathlib import Path

from PIL import Image

from sidestep import protocol
from sidestep.backends.wincam import LISTED
from sidestep.backends.windows import WindowsBackend
from sidestep.config import Config
from sidestep.engine import Engine

ORANGE = 230, 120, 10
PROGRAM = """
import cv2, time
camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
assert camera.isOpened(), "programs do not find the camera"
camera.read()
begun, good = time.monotonic(), 0
while time.monotonic() - begun < 6:
    found, picture = camera.read()
    good += found
print(good, picture.shape[1], picture.shape[0], *picture[360, 640])
"""
PAGE = b"""<video id=v muted autoplay></video><script>(async () => { let said; try {
  const media = navigator.mediaDevices, stop = (s) => s.getTracks().forEach((t) => t.stop());
  const all = (await media.enumerateDevices()).filter((d) => d.kind === 'videoinput');
  v.srcObject = await media.getUserMedia({ video: { width: 1280, height: 720 } });
  let n = 0; const count = () => { n++; v.requestVideoFrameCallback(count); }; v.requestVideoFrameCallback(count);
  await v.play(); await new Promise((r) => setTimeout(r, 5000));
  const c = document.createElement('canvas'); [c.width, c.height] = [v.videoWidth, v.videoHeight];
  const x = c.getContext('2d'); x.drawImage(v, 0, 0);
  said = JSON.stringify([v.srcObject.getTracks()[0].label, c.width, c.height, n, ...x.getImageData(100, 100, 1, 1).data]);
} catch (e) { said = String(e); } fetch('/', { method: 'POST', body: said }); })()</script>"""


class Orange:
    open = 0

    def __init__(self, name):
        Orange.open += 1
        out = io.BytesIO()
        Image.new("RGB", (1280, 720), ORANGE).save(out, "JPEG")
        self._picture = out.getvalue()

    def take(self, timeout):
        time.sleep(1 / 30)
        return self._picture

    def close(self):
        Orange.open -= 1


def wait(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(.1)
    raise SystemExit(f"timed out: {check.__code__.co_firstlineno}, {host.do('state', {}).get('camera')}")


def engine(folder, **settings):
    config = Config(folder)
    config.data.update(settings)
    made = Engine(config, WindowsBackend())
    made.start()
    return made


protocol.DISCOVERY_PORT = 25951
# Not tempfile.mkdtemp: only administrators get into that one, and Chrome runs as somebody else below.
root = Path(tempfile.gettempdir()) / f"sidestep-{os.getpid()}"
root.mkdir()
host = engine(root / "host", role="host", port=25950, name="host")
guest = engine(root / "guest", role="guest", port=25950, name="guest")
guest.backend.os_name, guest.backend.webcams, guest.backend.webcam = "macos", lambda: ["Orange"], Orange
guest.backend.forget_camera = lambda folder: None  # both are the same person on this computer
wait(lambda: host.do("state", {})["role"])
host.do("start_pairing", {})
guest.do("pair", {"address": "127.0.0.1", "code": host.do("state", {})["code"]})
camera = lambda: host.do("state", {})["camera"]
wait(camera)
host.do("set_camera", {"changes": {"on": True}})
wait(lambda: camera()["status"] == "ready" and camera()["names"] == ["Orange"])
assert not Orange.open

program = subprocess.Popen([sys.executable, "-c", PROGRAM], stdout=subprocess.PIPE, text=True)
wait(lambda: Orange.open, 20)
wait(lambda: camera()["status"] == "live")
said = program.communicate(timeout=30)[0].split()
print("OpenCV:", said)
good, width, height, *colour = map(int, said)
assert good > 100 and (width, height) == (1280, 720) and max(abs(a - b) for a, b in zip(colour, ORANGE[::-1])) < 6
wait(lambda: not Orange.open)
print("the camera went off when the program was done")

answers = []


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        print("Chrome asked for", self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        answers.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.send_response(200)
        self.end_headers()


web = http.server.ThreadingHTTPServer(("127.0.0.1", 25952), Page)
threading.Thread(target=web.serve_forever, daemon=True).start()
# As somebody who is not an administrator, like nearly everybody.
chrome = root / "chrome.cmd"
chrome.write_text('@"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --headless=new --no-first-run '
                  f'--use-fake-ui-for-media-stream --user-data-dir="{root}\\chrome" http://127.0.0.1:25952/\n')
subprocess.run(["runas", "/trustlevel:0x20000", str(chrome)], check=True)
wait(lambda: answers, 30)
print("Chrome:", answers[0])
assert "Sidestep Camera" in answers[0] and "1280,720" in answers[0]

host.do("set_camera", {"changes": {"on": False}})


def gone():
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, LISTED).Close()
    except FileNotFoundError:
        return True


wait(gone)
print("Camera test passed")
sys.stdout.flush()
os._exit(0)
