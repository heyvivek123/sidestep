"""Lets a built app update itself, from a made-up release on this computer that holds the same build.

Usage: python packaging/try_update.py <path to the program> <installer or disk image>
"""

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from sidestep.config import config_dir

program, file = Path(sys.argv[1]), Path(sys.argv[2])
data = file.read_bytes()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = data if self.path == "/file" else json.dumps({"tag_name": "v99.0.0", "assets": [{
            "name": file.name, "size": len(data), "browser_download_url": address + "file",
            "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = HTTPServer(("127.0.0.1", 0), Handler)
address = f"http://127.0.0.1:{server.server_port}/"
threading.Thread(target=server.serve_forever, daemon=True).start()
home = config_dir()


def url(other_than=None):
    for _ in range(600):
        try:
            found = (home / "address").read_text()
            if found != other_than:
                return found
        except OSError:
            pass
        time.sleep(0.1)
    raise SystemExit("the app did not start: " + (home / "sidestep.log").read_text("utf-8"))


def call(command):
    request = urllib.request.Request(first + command, data=None if command == "state" else b"{}")
    return json.load(urllib.request.urlopen(request, timeout=30))


began = time.monotonic()


def note(text):
    print(f"{time.monotonic() - began:5.1f} s  {text}", flush=True)


(home / "address").unlink(missing_ok=True)
process = subprocess.Popen([program], env={**os.environ, "SIDESTEP_UPDATES": address})
first, before = url(), program.stat()
assert call("state")["update"]["able"], "the app thinks that it cannot update itself"
note("open")
call("do/update")
try:
    process.wait(90)
except subprocess.TimeoutExpired:
    raise SystemExit(f"it did not close: {call('state')['update']}")
note("closed for the update")
first = url(other_than=first)
note("open again")
after = program.stat()
assert (before.st_ino, before.st_ctime_ns) != (after.st_ino, after.st_ctime_ns), "the program was not replaced"
update = call("state")["update"]
note(update)
print((home / "sidestep.log").read_text("utf-8")[-3000:])
# It is the same build under another number, so the new copy must notice that it is not 99.0.0.
assert "99.0.0 could not be installed" in update["error"]
left = [p.name for p in program.parents[2].parent.glob("*Sidestep*")] if sys.platform == "darwin" else []
assert not [n for n in left if n.endswith((".old", "new.app"))], left
subprocess.run([program, "--quit"], timeout=30, check=True)
print("Update test passed")
