"""The window's local web server: static files, state and commands.

It listens on this computer only, and every path starts with a random secret so
other programs and web pages cannot reach it.
"""

import json
import secrets
import socket
import struct
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import UserError
from .protocol import MAX_MESSAGE, ProtocolError
from .transfers import FolderReader

UI = Path(__file__).parent / "ui"
FILES = {
    "": ("index.html", "text/html"),
    "shared.css": ("shared.css", "text/css"),
    "app.css": ("app.css", "text/css"),
    "graphs.js": ("graphs.js", "text/javascript"),
    "devices.js": ("devices.js", "text/javascript"),
    "orbs.js": ("orbs.js", "text/javascript"),
    "maker.js": ("maker.js", "text/javascript"),
    "common.js": ("common.js", "text/javascript"),
    "quick": ("quick.html", "text/html"),
    "quick.js": ("quick.js", "text/javascript"),
    "peek": ("peek.html", "text/html"),
    "peek.js": ("peek.js", "text/javascript"),
    "app.js": ("app.js", "text/javascript"),
    "icon.png": ("icon.png", "image/png"),
    "urbanist.woff2": ("urbanist.woff2", "font/woff2"),
}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # The window may drop a connection at any time, for example on closing.
        if not isinstance(sys.exception(), (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def serve(engine, on_show, on_hide, on_quit, choose_folder=None, choose_files=None, on_panel=None, on_watch=None):
    """Return a server (not yet running) and the address to open.

    choose_folder shows the system's dialog and returns a path or None. It raises
    LookupError when there is no window that could show it. choose_files returns paths.
    on_panel gets what the quick panel asks for: "toggle", "close" or its height.
    on_watch opens the window for looking at a computer, or with None has it fill the screen or stop that,
    or closes it. It returns False when there is no window system.
    """
    secret = secrets.token_urlsafe(24)
    prefix = f"/{secret}/"

    class Handler(BaseHTTPRequestHandler):
        timeout = 120

        def log_message(self, *args):
            pass

        def _reply(self, status, body, kind="application/json", more={}):
            self.send_response(status)
            self.send_header("Content-Type", kind if kind.startswith(("image/", "font/")) else kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in more.items():
                self.send_header(key, value)
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _run(self, command, args):
            try:
                result, status = engine.do(command, args), 200
            except UserError as e:
                result, status = {"error": str(e)}, 400
            except (TypeError, ValueError, KeyError):
                result, status = {"error": "That did not work. Try again."}, 400
            self._reply(status, json.dumps(result).encode())

        def _send_file(self, query):
            """The request body is the file; it is streamed on, never stored.

            For a folder it is the length of a list of files, the list, then their contents.
            """
            args = dict(urllib.parse.parse_qsl(query))
            try:
                size, files = int(self.headers["Content-Length"]), None
                if "folder" in args:
                    length = int.from_bytes(self.rfile.read(4), "big")
                    if length > MAX_MESSAGE // 2:
                        raise UserError("That folder has too many files. Compress it first.")
                    files, size = json.loads(self.rfile.read(length)), size - 4 - length
                engine.send_file(args["to"], args["name"], size, self.rfile.read, files)
                self._reply(200, b"{}")
            except UserError as e:
                self._reply(400, json.dumps({"error": str(e)}).encode())
            except (KeyError, TypeError, ValueError, ProtocolError):
                self._reply(400, b'{"error": "That file could not be sent."}')

        def _pick_folder(self, query):
            """Let the user choose a folder on this computer and send it."""
            reader = None
            try:
                target = dict(urllib.parse.parse_qsl(query))["to"]
                path = choose_folder() if choose_folder else None
                if path:
                    reader = FolderReader(Path(path))
                    engine.send_file(target, reader.name, reader.size, reader.read, reader.files)
                self._reply(200, b"{}" if choose_folder else b'{"browser": true}')
            except LookupError:
                self._reply(200, b'{"browser": true}')
            except (UserError, ProtocolError) as e:
                self._reply(400, json.dumps({"error": str(e)}).encode())
            except OSError as e:
                reason = f"{e.filename} could not be read." if e.filename else "That folder could not be read."
                self._reply(400, json.dumps({"error": reason}).encode())
            finally:
                if reader:
                    reader.close()

        def _pick_files(self, query):
            """Let the user choose files on this computer and send them."""
            try:
                target = dict(urllib.parse.parse_qsl(query))["to"]
                for path in map(Path, choose_files() if choose_files else ()):
                    with open(path, "rb") as f:
                        engine.send_file(target, path.name, path.stat().st_size, f.read)
                self._reply(200, b"{}")
            except (UserError, ProtocolError) as e:
                self._reply(400, json.dumps({"error": str(e)}).encode())
            except (OSError, KeyError):
                self._reply(400, b'{"error": "That file could not be sent."}')

        def _look(self, query):
            """The newest picture of another computer's screen, once there is one."""
            args = dict(urllib.parse.parse_qsl(query, keep_blank_values=True))
            try:
                about, picture = engine.screens.look(
                    args["of"], float(args["after"]), args["cursor"], args["status"], int(args["width"]))
                self._reply(200, picture, "image/jpeg", about)
            except (KeyError, ValueError, TimeoutError):
                self._reply(400, b"{}")

        def _film(self, query):
            """All there is to see of another computer's screen, as it comes, for as long as the window reads it.

            Each part is the length of a description, that, the length of a picture, and the picture.
            """
            args = dict(urllib.parse.parse_qsl(query, keep_blank_values=True))
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

            def send(about, data):
                text = json.dumps(about).encode()
                self.wfile.write(struct.pack(">I", len(text)) + text + struct.pack(">I", len(data)) + data)

            engine.screens.film(args["of"], int(args["width"]), args.get("video", "").split(","), send,
                                "display" if args.get("what") == "display" else "film")

        def do_GET(self):
            name = self.path.removeprefix(prefix) if self.path.startswith(prefix) else None
            if name and name.startswith("look?"):
                self._look(name.partition("?")[2])
                return
            if name and name.startswith("film?"):
                self._film(name.partition("?")[2])
                return
            if name and name.startswith("peek?"):
                name = "peek"
            if name == "state":
                self._run("state", {})
            elif name == "waves":
                self._reply(200, json.dumps(engine.waves()).encode())
            elif name and name.startswith("copied/"):
                number = name.removeprefix("copied/")
                image = engine.copied_image(int(number)) if number.isdecimal() else None
                self._reply(200 if image else 404, image or b"", "image/png")
            elif name in FILES:
                file, kind = FILES[name]
                if name == "app.js":
                    print("Window opened")
                self._reply(200, (UI / file).read_bytes(), kind)
            else:
                self._reply(404, b"{}")

        def do_POST(self):
            if self.path == prefix + "quit":
                self._reply(200, b"{}")
                on_quit()
            elif self.path == prefix + "show":
                self._reply(200, b"{}")
                on_show()
            elif self.path == prefix + "hide":
                self._reply(200, b"{}")
                on_hide()
            elif self.path.startswith(prefix + "send?"):
                self._send_file(self.path.partition("?")[2])
            elif self.path.startswith(prefix + "files?"):
                self._pick_files(self.path.partition("?")[2])
            elif self.path.partition("?")[0] == prefix + "panel":
                self._reply(200, b"{}")
                what = self.path.partition("?")[2]
                height = what.removeprefix("height=")
                if on_panel:
                    on_panel(int(height) if height.isdecimal() else "close" if what == "close" else "toggle")
            elif self.path.partition("?")[0] == prefix + "watch":
                what = self.path.partition("?")[2]
                id_ = dict(urllib.parse.parse_qsl(what)).get("id")
                shown = on_watch(id_, what == "close") if on_watch else False
                self._reply(200, b"{}" if shown else b'{"browser": true}')
            elif self.path.startswith(prefix + "folder?"):
                self._pick_folder(self.path.partition("?")[2])
            elif self.path.startswith(prefix + "do/"):
                size = min(int(self.headers.get("Content-Length") or 0), 65536)
                try:
                    args = json.loads(self.rfile.read(size) or b"{}")
                except ValueError:
                    args = None
                self._run(self.path.removeprefix(prefix + "do/"), args)
            else:
                self._reply(404, b"{}")

    server = Server(("127.0.0.1", 0), Handler)
    return server, f"http://127.0.0.1:{server.server_port}{prefix}"
