"""The window's local web server: static files, state and commands.

It listens on this computer only, and every path starts with a random secret so
other programs and web pages cannot reach it.
"""

import json
import secrets
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import UserError

UI = Path(__file__).parent / "ui"
FILES = {
    "": ("index.html", "text/html"),
    "app.css": ("app.css", "text/css"),
    "graphs.js": ("graphs.js", "text/javascript"),
    "devices.js": ("devices.js", "text/javascript"),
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


def serve(engine, on_show, on_hide, on_quit):
    """Return a server (not yet running) and the address to open."""
    secret = secrets.token_urlsafe(24)
    prefix = f"/{secret}/"

    class Handler(BaseHTTPRequestHandler):
        timeout = 120

        def log_message(self, *args):
            pass

        def _reply(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind if kind.startswith(("image/", "font/")) else kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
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
            """The request body is the file; it is streamed on, never stored."""
            args = dict(urllib.parse.parse_qsl(query))
            try:
                size = int(self.headers["Content-Length"])
                engine.send_file(args["to"], args["name"], size, self.rfile.read)
                self._reply(200, b"{}")
            except UserError as e:
                self._reply(400, json.dumps({"error": str(e)}).encode())
            except (KeyError, TypeError, ValueError):
                self._reply(400, b'{"error": "That file could not be sent."}')

        def do_GET(self):
            name = self.path.removeprefix(prefix) if self.path.startswith(prefix) else None
            if name == "state":
                self._run("state", {})
            elif name == "waves":
                self._reply(200, json.dumps(engine.waves()).encode())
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
