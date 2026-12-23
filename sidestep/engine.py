"""Runs the host or guest role on a background event loop.

Everything here lives on one asyncio loop. Other threads only reach it through
call_soon_threadsafe (captured input) and Engine.do (commands from the window).
"""

import asyncio
import base64
import io
import json
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque

from . import audio, autostart, network, protocol, security
from .config import LOOKS, pick_look
from .keymap import SWAP_CTRL_META
from .protocol import Connection, ProtocolError
from .sound import ROUTES, GuestSound, HostSound
from .transfers import MAX_IMAGE, Offer, Transfers

NETWORK_ERRORS = (OSError, EOFError, TimeoutError, ProtocolError)
PAIRING_SECONDS = 300
PAIRING_ATTEMPTS = 5
DIRECTIONS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
GRID = 3  # computers sit on a grid from -3 to 3 around this one
MODIFIER_KEYS = {side + end for side in ("Control", "Shift", "Alt", "Meta") for end in ("Left", "Right")}
DEVICE_OPTIONS = {
    "speed": lambda v: min(3.0, max(0.25, float(v))),
    "swap_ctrl_meta": bool,
    "invert_scroll": bool,
}


def clamp(value, low, high):
    return max(low, min(high, value))


def log(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


def lan_address():
    """The address other computers most likely reach us at. Sends no packets."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return None


class UserError(Exception):
    """A problem worth showing in the window as is."""


class Engine:
    def __init__(self, config, backend):
        self.config, self.backend = config, backend
        self.loop = asyncio.new_event_loop()
        self.certificate = security.ensure_certificate(config.dir)
        self.fingerprint = security.own_fingerprint(self.certificate)
        self.role = None
        self.on_appearance = lambda mode: None  # set by the window
        self._tasks = []
        self.transfers = Transfers(self)
        self._last_clip = None  # ("text", str) or ("image", png bytes)
        self._clip_token = object()
        self._clip_lock = None

    # Lifecycle, called from the main thread

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        asyncio.run_coroutine_threadsafe(self._start_role(), self.loop).result(10)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    async def hurry(self, connection):
        await asyncio.to_thread(network.hurry, connection.writer.get_extra_info("socket"))

    def stop(self):
        asyncio.run_coroutine_threadsafe(self._stop_role(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)

    def do(self, command, args):
        """Run a window command and wait for its result."""
        handler = getattr(self, "do_" + command, None) or getattr(self.role, "do_" + command, None)
        if not handler:
            raise UserError("That action is not available right now.")

        async def call():
            result = handler(**args)
            return await result if asyncio.iscoroutine(result) else result

        return asyncio.run_coroutine_threadsafe(call(), self.loop).result(30)

    def do_if_host(self, command):
        """Run a host command, or nothing when this computer is not the host."""
        if isinstance(self.role, Host):
            self.do(command, {})

    async def _start_role(self):
        self._clip_lock = self._clip_lock or asyncio.Lock()
        self.role = {"host": Host, "guest": Guest}.get(self.config["role"], lambda e: None)(self)
        if self.role:
            await self.role.start()
            self._tasks = [asyncio.create_task(self._watch_clipboard())]

    async def _stop_role(self):
        for task in list(self._tasks):
            task.cancel()
        self._tasks = []
        if self.role:
            await self.role.stop()
        self.role = None

    # Commands and state

    async def do_state(self):
        return {
            "role": self.config["role"],
            "id": self.config["id"],
            "name": self.config["name"],
            "look": self.config["look"],
            "os": self.backend.os_name,
            "problem": self.backend.problem(),
            "fixable": hasattr(self.backend, "fix_problem"),
            "address": lan_address(),
            "port": self.config["port"],
            "clipboard": self.config["clipboard"],
            "appearance": self.config["appearance"],
            "autostart": autostart.is_enabled(),
            "edge_delay_ms": self.config["edge_delay_ms"],
            "transfers": self.transfers.state(),
            "cable": audio.CABLES,
            "sound": self.role.sound.view() if self.role else None,
            **(self.role.state() if self.role else {}),
        }

    async def do_set_role(self, role):
        if role not in ("host", "guest"):
            raise UserError("Unknown role.")
        await self._stop_role()
        self.config["role"] = role
        await self._start_role()

    def do_set_sound(self, name, changes):
        if not self.role:
            raise UserError("Choose what this computer does first.")
        try:
            self.role.sound.set_route(name, changes)
        except ProtocolError as e:
            raise UserError(str(e)) from None

    async def do_set_output(self, id, name):
        if not self.role:
            raise UserError("Choose what this computer does first.")
        try:
            await self.role.sound.set_output(id, name)
        except audio.SoundError as e:
            raise UserError(str(e)) from None

    def do_get_cable(self, os):
        """Open the page of the driver that lets other programs use a shared microphone."""
        cable = audio.CABLES.get({"windows": "win32", "macos": "darwin"}.get(os))
        if cable:
            webbrowser.open(cable[2])

    def do_fix_problem(self):
        self.backend.fix_problem()

    def do_set_name(self, name):
        name = str(name).strip()[:40]
        if not name:
            raise UserError("Enter a name for this computer.")
        self.config["name"] = name

    def do_set_setting(self, key, value):
        if key == "clipboard":
            self.config[key] = bool(value)
        elif key == "appearance":
            if value not in ("light", "dark", "system"):
                raise UserError("Unknown setting.")
            self.config[key] = value
            self.on_appearance(value)
        elif key == "autostart":
            autostart.set_enabled(bool(value))
        elif key == "edge_delay_ms":
            self.config[key] = clamp(int(value), 0, 1000)
        else:
            raise UserError("Unknown setting.")

    def waves(self):
        """What the sound routes have just carried, for the window to draw. Call from any thread."""
        role = self.role
        if not role:
            return {}
        return {name: base64.b64encode(role.sound.scopes[what].recent()).decode() for name, what in ROUTES.items()}

    # Files

    def send_file(self, target, name, size, read):
        """Send a file read with the blocking function read(n). Call from any thread."""
        async def send():
            if not self.role:
                raise UserError("Choose what this computer does first.")
            peer = self.role.peer_name(target)
            if not peer:
                raise UserError("That computer is not connected.")
            transfer = self.transfers.add("file", name, size, peer, False)
            await self._deliver(transfer, target, read)
            if transfer.error:
                raise UserError(transfer.error)

        try:
            asyncio.run_coroutine_threadsafe(send(), self.loop).result()
        finally:
            self.transfers.latest = time.monotonic()

    async def _deliver(self, transfer, target, read):
        try:
            await self.role.deliver(transfer, target, read)
        except ProtocolError as e:
            transfer.finish(str(e))
        except NETWORK_ERRORS:
            transfer.finish("The connection dropped. Try again.")
        except BaseException:
            transfer.finish("Stopped.")
            raise
        transfer.finish()

    def do_clear_transfers(self):
        self.transfers.clear()

    def do_reveal(self, id):
        """Show a received file in Finder, Explorer or the file manager."""
        transfer = self.transfers.find(id)
        if not transfer or not transfer.path or not transfer.path.exists():
            raise UserError("That file has been moved or deleted.")
        path = str(transfer.path)
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{path}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", str(transfer.path.parent)])

    # Clipboard, shared by both roles

    def _read_clipboard(self):
        text = self.backend.get_clipboard()
        if text:
            return ("text", text.replace("\r\n", "\n"))
        image = self.backend.get_image()
        return ("image", image) if image else None

    async def _watch_clipboard(self):
        first = True
        while True:
            if self.config["clipboard"]:
                async with self._clip_lock:
                    token = await asyncio.to_thread(self.backend.clipboard_token)
                    clip = None
                    if token != self._clip_token:
                        self._clip_token = token
                        clip = await asyncio.to_thread(self._read_clipboard)
                    if clip and clip != self._last_clip:
                        self._last_clip = clip
                        # Never send what a password manager marks as secret, nor
                        # whatever was on the clipboard before we started.
                        secret = await asyncio.to_thread(self.backend.clipboard_is_secret)
                        if not first and not secret:
                            self.share_clip(clip)
                first = False
            await asyncio.sleep(0.6)

    def share_clip(self, clip, skip=None):
        """Send the clipboard to every connected computer except skip."""
        kind, content = clip
        if kind == "text":
            if len(content.encode("utf-8", "replace")) <= protocol.MAX_CLIPBOARD:
                for id_, connection in self.role.connections().items():
                    if id_ != skip:
                        connection.send("clip", text=content)
        elif len(content) <= MAX_IMAGE:
            for id_ in self.role.connections():
                if id_ != skip:
                    transfer = self.transfers.add("image", "", len(content), id_, False)
                    self.spawn(self._deliver(transfer, id_, io.BytesIO(content).read))

    async def receive_clip(self, clip, sender):
        kind, content = clip
        if not self.config["clipboard"] or not isinstance(content, (str, bytes)):
            return
        async with self._clip_lock:
            # The watcher will read this back, recognise it and not return it. If
            # the user copies something in the meantime, it sees that instead.
            self._last_clip = (kind, content.replace("\r\n", "\n")) if kind == "text" else clip
            put = self.backend.set_clipboard if kind == "text" else self.backend.set_image
            await asyncio.to_thread(put, content)
        if self.config["role"] == "host":
            self.share_clip(clip, skip=sender)

    def spawn(self, coroutine):
        """Run something in the background until it ends or the role changes."""
        task = asyncio.create_task(coroutine)
        self._tasks.append(task)
        task.add_done_callback(lambda t: t in self._tasks and self._tasks.remove(t))


class Link:
    """Host side: one connected guest."""

    def __init__(self, connection, device_id, options, screen):
        self.connection, self.id, self.options = connection, device_id, options
        self.width, self.height = screen
        self.sound = None  # what its window last heard about sound
        self.delays = deque(maxlen=60)  # milliseconds there and back, newest last


def read_screen(message):
    w, h = message.get("w"), message.get("h")
    if not all(isinstance(v, int) and 0 < v < 100_000 for v in (w, h)):
        raise ProtocolError("bad screen size")
    return w, h


class Host:
    """The computer with the mouse and keyboard."""

    def __init__(self, engine):
        self.engine, self.config, self.backend = engine, engine.config, engine.backend
        self.links = {}
        self.active = None  # Link receiving input; None while input stays here
        self.x = self.y = 0.0  # cursor position on the active guest
        self.keys, self.buttons = set(), set()
        self.locked = False
        self.code = None
        self.error = None
        self.sound = HostSound(self)
        self.offers = {}  # transfer id -> Offer waiting for its guest
        self._server = None
        self.notice = None  # why the cursor last had to come back
        self._recaptures = []  # when capturing had to be started again
        self._cursor = self._cursor_was = None
        self._measured = 0.0  # when the screen was last measured
        self._room = self._moved = 0  # pixels to the nearest edge; when the cursor last moved
        self._crossing = None  # (direction, timer) while pushing against an edge
        self._tasks = []
        self._handlers = set()

    async def start(self):
        try:
            self._server = await asyncio.start_server(
                self._accept, "0.0.0.0", self.config["port"],
                ssl=security.server_context(self.engine.certificate), ssl_handshake_timeout=10)
        except OSError:
            self.error = (
                f"Port {self.config['port']} is in use. Close the other program using it, "
                "then restart Sidestep.")
            return
        self._tasks = [asyncio.create_task(self._watch_edges()), asyncio.create_task(self._announce())]
        self.sound.start()

    async def stop(self):
        self._go_local()
        self._cancel_crossing()
        await self.sound.stop()
        for task in [*self._tasks, *self._handlers]:
            task.cancel()
        if self._server:
            self._server.close()
        await asyncio.gather(*self._tasks, *self._handlers, return_exceptions=True)

    def state(self):
        return {
            "error": self.error or self.notice,
            "code": self.code["value"] if self._pairing_open() else None,
            "locked": self.locked,
            "active": self.active.id if self.active else None,
            "devices": [
                {
                    "id": id_, "name": d["name"], "os": d["os"], "x": d["x"], "y": d["y"],
                    "look": d["look"], "online": id_ in self.links,
                    "delays": list(self.links[id_].delays) if id_ in self.links else [],
                    **{key: d[key] for key in DEVICE_OPTIONS},
                }
                for id_, d in self.config["devices"].items()
            ],
        }

    # Commands

    def do_start_pairing(self):
        self.code = {
            "value": security.new_code(),
            "expires": time.monotonic() + PAIRING_SECONDS,
            "attempts": PAIRING_ATTEMPTS,
        }

    def do_cancel_pairing(self):
        self.code = None

    def do_move_device(self, id, x, y):
        devices = self.config["devices"]
        x, y = int(x), int(y)
        if abs(x) > GRID or abs(y) > GRID or (x, y) == (0, 0):
            raise UserError("That spot is not available.")
        for other in devices.values():
            if (other["x"], other["y"]) == (x, y):  # occupied: trade places
                other["x"], other["y"] = devices[id]["x"], devices[id]["y"]
        devices[id].update(x=x, y=y)
        self.config.save()

    def do_set_device(self, id, key, value):
        if key not in DEVICE_OPTIONS:
            raise UserError("Unknown setting.")
        self.config["devices"][id][key] = DEVICE_OPTIONS[key](value)
        self.config.save()

    def do_set_look(self, look, id=None):
        """Give a computer, or this one, a gradient. One that has it already takes the old one."""
        if look not in LOOKS:
            raise UserError("Unknown gradient.")
        computers = {None: self.config, **self.config["devices"]}
        chosen = computers[None if id == self.config["id"] else id]
        for computer in computers.values():
            if computer is not chosen and computer["look"] == look:
                computer["look"] = chosen["look"]
        chosen["look"] = look
        self.config.save()

    async def do_forget_device(self, id):
        self.config["devices"].pop(id, None)
        self.config.save()
        if id in self.links:
            await self._drop(self.links[id])
        self.sound.update()

    def do_switch(self, id=None):
        if id is None:
            self._go_local()
            return
        link = self.links.get(id)
        if not link:
            raise UserError("That computer is not connected.")
        if not self._go_to(link, link.width / 2, link.height / 2):
            raise UserError("Another program is holding the mouse or keyboard. Close any open menu and try again.")

    def do_set_locked(self, locked):
        self.locked = bool(locked)

    # Connections

    async def _announce(self):
        packet = json.dumps({
            "sidestep": protocol.VERSION, "id": self.config["id"],
            "name": self.config["name"], "port": self.config["port"],
        }).encode()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            while True:
                try:
                    s.sendto(packet, ("255.255.255.255", protocol.DISCOVERY_PORT))
                except OSError:
                    pass  # no network at the moment
                await asyncio.sleep(2)

    def _pairing_open(self):
        c = self.code
        return bool(c and c["attempts"] > 0 and time.monotonic() < c["expires"])

    async def _accept(self, reader, writer):
        task = asyncio.current_task()
        self._handlers.add(task)
        connection = Connection(reader, writer)
        link = None
        try:
            id_, channel = await self._handshake(connection)
            if channel == "files":
                await self._serve_files(connection, id_)
            elif channel == "sound":
                await self.engine.hurry(connection)
                await self.sound.serve(connection, id_)
            else:
                await self.engine.hurry(connection)
                link = await self._connect_link(connection, id_)
                await self._serve(link)
        except ProtocolError as e:
            connection.send("error", message=str(e))
        except (*NETWORK_ERRORS, asyncio.CancelledError):
            pass
        finally:
            self._handlers.discard(task)
            if link:
                await self._drop(link)
            await connection.close()

    async def _handshake(self, connection):
        hello = await connection.expect("hello")
        if hello.get("v") != protocol.VERSION:
            raise ProtocolError("The two computers run different versions of Sidestep.")
        id_, name, os_name = (str(hello.get(k, ""))[:64] for k in ("id", "name", "os"))
        if not id_ or id_ == self.config["id"]:
            raise ProtocolError("A computer cannot connect to itself.")
        if hello.get("pair"):
            await self._pair(connection, id_, name, os_name)
        device = self.config["devices"].get(id_)
        if not device:
            raise ProtocolError("not paired")

        nonce = security.new_nonce()
        connection.send("challenge", nonce=nonce)
        answer = await connection.expect("answer")
        parts = (nonce, str(answer.get("nonce")), self.engine.fingerprint)
        if not security.same(answer.get("proof"), security.prove(device["token"], "guest", *parts)):
            raise ProtocolError("not paired")
        connection.send("welcome", proof=security.prove(device["token"], "host", *parts), look=self.config["look"])
        connection.limit = protocol.MAX_MESSAGE
        device["name"], device["os"] = name or device["name"], os_name
        self.config.save()
        return id_, hello.get("channel")

    async def _connect_link(self, connection, id_):
        screen = read_screen(await connection.expect("screen"))
        device = self.config["devices"].get(id_)
        if not device:
            raise ProtocolError("not paired")
        if id_ in self.links:  # a reconnect replaces the stale link
            await self._drop(self.links[id_])
        link = self.links[id_] = Link(connection, id_, device, screen)
        self.sound.update()
        return link

    async def _pair(self, connection, id_, name, os_name):
        if not self._pairing_open():
            raise ProtocolError("Choose Add computer on the other computer first, then use the code it shows.")
        self.code["attempts"] -= 1
        pairing = security.Pairing(False, self.code["value"])
        connection.send("pair", message=pairing.message)
        reply = await connection.expect("pair")
        try:
            pairing.finish(str(reply.get("message")), self.engine.fingerprint)
        except Exception as e:  # spake2 raises several types for bad input
            raise ProtocolError("Pairing failed.") from e
        if not security.same(reply.get("proof"), pairing.proof("guest")):
            raise ProtocolError("That code is not right. Check it and try again.")
        self.code = None
        connection.send("paired", proof=pairing.proof("host"),
                        id=self.config["id"], name=self.config["name"], look=self.config["look"])
        devices = self.config["devices"]
        previous = devices.get(id_)
        x, y = (previous["x"], previous["y"]) if previous else self._free_spot()
        used = [self.config["look"], *(d["look"] for d in devices.values())]
        devices[id_] = {
            "look": previous["look"] if previous else pick_look(used),
            "name": name or "Computer", "os": os_name, "token": pairing.token, "x": x, "y": y,
            "speed": 1.0, "swap_ctrl_meta": False, "invert_scroll": False,
        }
        self.config.save()

    def _free_spot(self):
        taken = {(d["x"], d["y"]) for d in self.config["devices"].values()} | {(0, 0)}
        cells = [(x, y) for x in range(-GRID, GRID + 1) for y in range(-GRID, GRID + 1)]
        free = [cell for cell in cells if cell not in taken]
        # Closest first; prefer the same row, then the right-hand side.
        return min(free, key=lambda c: (abs(c[0]) + abs(c[1]), abs(c[1]), -c[0]))

    async def _serve(self, link):
        wifi = await asyncio.to_thread(network.CalmWifi)
        pinger = asyncio.create_task(protocol.keep_alive(link.connection))
        timer = asyncio.create_task(self._time(link))
        try:
            while True:
                message = await link.connection.receive()
                if message["t"] == "screen":
                    link.width, link.height = read_screen(message)
                elif message["t"] == "clip":
                    await self.engine.receive_clip(("text", message.get("text")), link.id)
                elif message["t"] == "route":
                    try:
                        self.sound.set_route(message.get("name"), message.get("changes"))
                    except (TypeError, ValueError) as e:
                        raise ProtocolError("malformed message") from e
                elif message["t"] == "echo":
                    sent = message.get("at")
                    if isinstance(sent, float):
                        link.delays.append(round(max(0.0, time.monotonic() - sent) * 1000, 1))
                elif message["t"] == "look":
                    if message.get("look") in LOOKS:
                        self.do_set_look(message["look"], link.id)
                elif message["t"] == "microphones":
                    self.sound.heard_of(link.id, message.get("names"), message.get("outputs"))
                elif message["t"] == "output":
                    self.engine.spawn(self._set_output(message.get("id"), message.get("name")))
                elif message["t"] == "stream_failed":
                    self.sound.failed(link, message)
        finally:
            pinger.cancel()
            timer.cancel()
            wifi.close()

    async def _set_output(self, id_, name):
        try:
            await self.sound.set_output(id_, name)
        except audio.SoundError as e:
            log(f"choosing the output: {e}")

    async def _time(self, link):
        """Measure how quickly the other computer answers."""
        while True:
            await asyncio.sleep(1)
            link.connection.send("echo", at=time.monotonic())

    async def _drop(self, link):
        if self.links.get(link.id) is link:
            del self.links[link.id]
            self.sound.dropped(link)
        if self.active is link:
            self._go_local()  # never strand the user on a computer that is gone
        await link.connection.close()

    # Files and clipboard

    def connections(self):
        return {id_: link.connection for id_, link in self.links.items()}

    def peer_name(self, id_):
        return self.config["devices"][id_]["name"] if id_ in self.links else None

    async def deliver(self, transfer, target, read):
        """Offer something to a guest and wait until it has collected it."""
        offer = self.offers[transfer.id] = Offer(transfer, read, target)
        try:
            self.links[target].connection.send("offer", id=transfer.id)
            async with asyncio.timeout(15):
                while not offer.taken and not offer.finished.done():
                    await asyncio.sleep(0.02)
            await offer.finished
        finally:
            del self.offers[transfer.id]

    async def _serve_files(self, connection, id_):
        request = await connection.receive(10)
        if request["t"] == "put":
            name = self.config["devices"][id_]["name"]
            image = await self.engine.transfers.receive(connection, request, name)
            if image:
                await self.engine.receive_clip(("image", image), id_)
            return
        offer = self.offers.get(request.get("id")) if request["t"] == "fetch" else None
        if not offer or offer.target != id_ or offer.taken:
            raise ProtocolError("That file is no longer available.")
        offer.taken = True
        t = offer.transfer
        connection.send("file", purpose=t.purpose, name=t.name, size=t.size)
        try:
            await self.engine.transfers.send(connection, t, offer.read)
            offer.finished.set_result(None)
        except BaseException as e:
            if not offer.finished.done():
                offer.finished.set_exception(e if isinstance(e, Exception) else EOFError())
            raise

    # Moving between computers

    def _neighbour(self, direction):
        """The next reachable computer that way: a Link, "local" or None.

        Computers that are offline are skipped over.
        """
        dx, dy = DIRECTIONS[direction]
        x, y = (self.active.options["x"], self.active.options["y"]) if self.active else (0, 0)
        spots = {(l.options["x"], l.options["y"]): l for l in self.links.values()}
        spots[0, 0] = "local"
        while max(abs(x), abs(y)) <= GRID:
            x, y = x + dx, y + dy
            if (x, y) in spots:
                return spots[x, y]
        return None

    async def _watch_edges(self):
        """Notice the local cursor resting against an edge that leads somewhere."""
        while True:
            pause = 0.2
            try:
                if self.active:
                    self._check_capture()
                    pause = 0.05
                elif not self.locked and self.links:
                    self._push(self._local_edge())
                    pause = self._pace()
            except Exception as e:  # one bad moment must not end crossing for good
                log(f"watching the screen edges: {e!r}")
                pause = 0.5
            await asyncio.sleep(pause)

    def _local_edge(self):
        now = time.monotonic()
        if now - self._measured > 0.5:  # asking every time is slow
            self._screen, self._measured = self.backend.screen(), now
        left, top, width, height = self._screen
        cursor = self._cursor = self.backend.cursor()
        # Neither is known while the computer is locked, asleep or changing displays.
        if not cursor or width <= 0 or height <= 0:
            return None
        x, y = cursor[0] - left, cursor[1] - top
        self._room = min(x, y, width - x, height - y)
        return self._edge(cursor[0] - left, cursor[1] - top, width, height)

    def _pace(self):
        """How long until the cursor needs another look: often only where it could cross soon."""
        now = time.monotonic()
        if self._cursor != self._cursor_was:
            self._cursor_was, self._moved = self._cursor, now
        if now - self._moved > 1:
            return 0.03
        return 0.008 if self._room < 200 else 0.016

    def _check_capture(self):
        """Take the input back when the system has stopped giving it to us."""
        if self.backend.still_grabbed():
            return
        if not self.backend.cursor():
            log("the screen was locked or a prompt opened; returning")
            self._go_local()
            return
        now = time.monotonic()
        self._recaptures = [t for t in self._recaptures if now - t < 5] + [now]
        log("lost hold of the mouse; taking it again")
        self._let_go(self.active)
        self.backend.ungrab()
        if len(self._recaptures) > 3 or not self.backend.grab(self._captured):
            self._recaptures = []
            self._go_local()
            self.notice = (
                "Windows would not let Sidestep hold the mouse, so the cursor came back. If a program "
                "running as administrator is open, such as Task Manager, minimise it and try again.")

    def _let_go(self, link):
        """Release what is held on the guest, as we may never see it released here."""
        for name in list(self.buttons):
            self._on_button(link, name, False)
        for name in list(self.keys):
            self._on_key(link, name, False)

    @staticmethod
    def _edge(x, y, width, height):
        # The far edge can sit a fraction of a pixel past the last whole one (macOS).
        if x < 1:
            return "left"
        if x >= width - 1:
            return "right"
        if y < 1:
            return "up"
        if y >= height - 1:
            return "down"
        return None

    def _push(self, direction):
        """Cross over once the cursor has pressed the same edge for the set delay."""
        if self._crossing and self._crossing[0] == direction:
            return
        self._cancel_crossing()
        if direction and not self.locked and self._neighbour(direction):
            delay = self.config["edge_delay_ms"] / 1000
            timer = self.engine.loop.call_later(delay, self._cross, direction)
            self._crossing = (direction, timer)

    def _cancel_crossing(self):
        if self._crossing:
            self._crossing[1].cancel()
            self._crossing = None

    def _cross(self, direction):
        self._crossing = None
        target = self._neighbour(direction)
        # Crossing in the middle of a drag would leave the button stuck.
        if not target or self.locked or self.buttons or (not self.active and self.backend.buttons_down()):
            return
        if self.active:
            fx, fy = self.x / self.active.width, self.y / self.active.height
        else:
            if self._local_edge() != direction:
                return
            left, top, width, height = self.backend.screen()
            x, y = self.backend.cursor()
            fx, fy = (x - left) / width, (y - top) / height
        width, height = (
            self.backend.screen()[2:] if target == "local" else (target.width, target.height))
        # Arrive just inside the facing edge, at the same relative height or width.
        inset = 4
        x = {"left": width - 1 - inset, "right": inset}.get(direction, fx * width)
        y = {"up": height - 1 - inset, "down": inset}.get(direction, fy * height)
        if target == "local":
            self._go_local((x, y))
        else:
            self._go_to(target, x, y)

    def _go_to(self, link, x, y):
        if self.active is link:
            return True
        self._cancel_crossing()
        if self.active:
            self._leave()
        elif not self.backend.grab(self._captured):
            return False
        self.active, self.notice = link, None
        self.x, self.y = clamp(x, 0, link.width - 1), clamp(y, 0, link.height - 1)
        link.connection.send("enter", x=int(self.x), y=int(self.y))
        return True

    def _leave(self):
        self.active.connection.send("leave")
        self.active = None
        self.keys.clear()
        self.buttons.clear()

    def _go_local(self, position=None):
        if not self.active:
            return
        self._cancel_crossing()
        self._leave()
        self.backend.ungrab()
        left, top, width, height = self.backend.screen()
        x, y = position or (width / 2, height / 2)
        self.backend.warp(left + clamp(x, 0, width - 1), top + clamp(y, 0, height - 1))

    # Captured input

    def _captured(self, kind, *args):
        """Called on the capture thread."""
        self.engine.loop.call_soon_threadsafe(self._on_input, kind, *args)

    def _on_input(self, kind, *args):
        if self.active:  # late events can arrive just after returning
            getattr(self, "_on_" + kind)(self.active, *args)

    def _on_motion(self, link, dx, dy):
        speed = link.options["speed"]
        x, y = self.x + dx * speed, self.y + dy * speed
        self.x, self.y = clamp(x, 0, link.width - 1), clamp(y, 0, link.height - 1)
        link.connection.send_motion(int(self.x), int(self.y))
        self._push(None if self.buttons else self._edge(x, y, link.width, link.height))

    def _on_button(self, link, name, down):
        (self.buttons.add if down else self.buttons.discard)(name)
        link.connection.send("button", name=name, down=down)

    def _on_scroll(self, link, dx, dy):
        sign = -1 if link.options["invert_scroll"] else 1
        link.connection.send("scroll", dx=dx * sign, dy=dy * sign)

    def _on_key(self, link, name, down):
        if down == (name in self.keys):
            return  # auto-repeat; the guest repeats held keys by itself
        (self.keys.add if down else self.keys.discard)(name)
        if name == "Escape" and down and self._holding("Control") and self._holding("Alt"):
            self._go_local()
            return
        if link.options["swap_ctrl_meta"]:
            name = SWAP_CTRL_META.get(name, name)
        link.connection.send("key", name=name, down=down)

    def _holding(self, modifier):
        return modifier + "Left" in self.keys or modifier + "Right" in self.keys


class Guest:
    """A computer controlled by a host."""

    def __init__(self, engine):
        self.engine, self.config, self.backend = engine, engine.config, engine.backend
        self.sound = GuestSound(self)
        self.found = {}  # id -> name, address, port, seen
        self.sessions = {}  # host id -> Connection
        self.status = {}  # host id -> message explaining why it is not connected
        self.controlled_by = None
        self.keys, self.buttons = set(), set()
        self._target = None  # where the cursor goes next
        self._last_input = 0.0
        self._screen, self._measured = None, 0.0
        self._repeat = None
        self._transport = None
        self._tasks = {}

    async def start(self):
        try:
            self._transport, _ = await self.engine.loop.create_datagram_endpoint(
                lambda: _Listener(self), local_addr=("0.0.0.0", protocol.DISCOVERY_PORT))
        except OSError:
            pass  # typing the address by hand still works
        for id_ in self.config["hosts"]:
            self._follow(id_)

    async def stop(self):
        if self._transport:
            self._transport.close()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def state(self):
        now = time.monotonic()
        return {
            "controlled": self.controlled_by is not None,
            "hosts": [
                {"id": id_, "name": h["name"], "look": h["look"], "online": id_ in self.sessions,
                 "status": self.status.get(id_)}
                for id_, h in self.config["hosts"].items()
            ],
            "found": [
                {"id": id_, "name": f["name"], "address": f["address"], "port": f["port"]}
                for id_, f in self.found.items()
                if now - f["seen"] < 8 and id_ not in self.config["hosts"]
            ],
        }

    # Commands

    async def do_pair(self, address, code, port=None):
        address = str(address).strip()
        code = "".join(c for c in str(code) if c.isdigit())
        if not address:
            raise UserError("Enter the address shown on the other computer.")
        if len(code) != 6:
            raise UserError("Enter all 6 digits of the code.")
        port = int(port or self.config["port"])
        try:
            connection = await self._connect(address, port)
        except NETWORK_ERRORS:
            raise UserError(
                f"No answer from {address}. Check that both computers are on the same network and "
                "that the other computer's firewall allows Sidestep.") from None
        try:
            self._hello(connection, pair=True)
            offer = await connection.expect("pair")
            fingerprint = security.peer_fingerprint(connection.writer)
            pairing = security.Pairing(True, code)
            try:
                pairing.finish(str(offer.get("message")), fingerprint)
            except Exception as e:
                raise ProtocolError("Pairing failed.") from e
            connection.send("pair", message=pairing.message, proof=pairing.proof("guest"))
            done = await connection.expect("paired")
            if not security.same(done.get("proof"), pairing.proof("host")):
                raise ProtocolError("Pairing failed.")
            id_ = str(done["id"])
            self.config["hosts"].pop(id_, None)
            self.config["hosts"][id_] = {
                "look": self._host_look(done), "name": str(done["name"])[:64], "token": pairing.token,
                "fingerprint": fingerprint, "address": address, "port": port,
            }
            self.config.save()
        except ProtocolError as e:
            raise UserError(str(e)) from None
        except NETWORK_ERRORS:
            raise UserError("The connection dropped while pairing. Try again.") from None
        finally:
            await connection.close()
        self._follow(id_)

    async def do_forget_host(self, id):
        self.config["hosts"].pop(id, None)
        self.config.save()
        task = self._tasks.pop(id, None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.status.pop(id, None)

    # Connection

    def _follow(self, id_):
        if id_ in self._tasks:
            self._tasks[id_].cancel()
        self._tasks[id_] = asyncio.create_task(self._stay_connected(id_))

    async def _connect(self, address, port):
        async with asyncio.timeout(6):
            return Connection(*await asyncio.open_connection(
                address, port, ssl=security.client_context(), server_hostname=""))

    def _hello(self, connection, pair=False, channel="input"):
        connection.send("hello", v=protocol.VERSION, id=self.config["id"],
                        name=self.config["name"], os=self.backend.os_name, pair=pair, channel=channel)

    async def _stay_connected(self, id_):
        while True:
            host = self.config["hosts"][id_]
            places = [(host["address"], host["port"])]
            if id_ in self.found:  # the address may have changed since last time
                places.insert(0, (self.found[id_]["address"], self.found[id_]["port"]))
            for place in dict.fromkeys(places):
                try:
                    await self._session(id_, host, place)
                except ProtocolError as e:
                    self.status[id_] = (
                        "This computer was removed there. Forget it here and pair again."
                        if str(e) == "not paired" else str(e))
                except NETWORK_ERRORS:
                    self.status.setdefault(id_, "Looking for this computer on the network.")
            await asyncio.sleep(1.5)

    async def _authenticate(self, connection, host, channel):
        """Prove to each other that both sides are the computers that paired."""
        fingerprint = security.peer_fingerprint(connection.writer)
        if not security.same(fingerprint, host["fingerprint"]):
            raise ProtocolError("Another computer answered at this address. Not connecting.")
        self._hello(connection, channel=channel)
        challenge = await connection.expect("challenge")
        nonce = security.new_nonce()
        parts = (str(challenge.get("nonce")), nonce, fingerprint)
        connection.send("answer", nonce=nonce, proof=security.prove(host["token"], "guest", *parts))
        welcome = await connection.expect("welcome")
        if not security.same(welcome.get("proof"), security.prove(host["token"], "host", *parts)):
            raise ProtocolError("The other computer could not prove its identity.")
        connection.limit = protocol.MAX_MESSAGE
        look = self._host_look(welcome, host)
        if look != host["look"]:
            host["look"] = look
            self.config.save()

    def do_set_look(self, look, id=None):
        """The host decides, so that this computer looks the same everywhere."""
        if look not in LOOKS:
            raise UserError("Unknown gradient.")
        if not self.sessions:
            raise UserError("Connect to your main computer first.")
        for connection in self.sessions.values():
            connection.send("look", look=look)

    def _take_looks(self, id_, computers):
        """Follow gradients chosen on the host."""
        looks = {c["id"]: c for c in computers}
        host, own = self.config["hosts"][id_], looks[self.config["id"]]["look"]
        look = self._host_look(looks[id_], host)
        if own in LOOKS and (own, look) != (self.config["look"], host["look"]):
            host["look"] = look
            self.config["look"] = own

    def _host_look(self, message, host=None):
        """The gradient a host uses for itself, unless another host here already has it."""
        used = [h["look"] for h in self.config["hosts"].values() if h is not host]
        look = message.get("look")
        if look in LOOKS and look not in used:
            return look
        return host["look"] if host else pick_look(used)

    async def _session(self, id_, host, place):
        connection = await self._connect(*place)
        tasks, wifi = [], None
        try:
            await self._authenticate(connection, host, "input")
            await self.engine.hurry(connection)
            wifi = await asyncio.to_thread(network.CalmWifi)
            if (host["address"], host["port"]) != place:
                host["address"], host["port"] = place
                self.config.save()
            self.sessions[id_] = connection
            self.status.pop(id_, None)
            tasks = [asyncio.create_task(protocol.keep_alive(connection)),
                     asyncio.create_task(self._report_screen(connection)),
                     asyncio.create_task(self._stay_awake(connection))]
            self.sound.opened(id_, connection)
            while True:
                await self._handle(id_, connection, await connection.receive())
        finally:
            for task in tasks:
                task.cancel()
            if wifi:
                wifi.close()
            if self.sessions.get(id_) is connection:
                del self.sessions[id_]
                await self.sound.closed(id_)
            if self.controlled_by is connection:
                self._release()
            await connection.close()

    async def _stay_awake(self, connection):
        """Wi-Fi dozes between messages to save power, which delays the next movement by up
        to 100 ms. Saying something often keeps it awake while this computer is in use."""
        while True:
            if self.controlled_by is connection and time.monotonic() - self._last_input < 30:
                connection.send("ping")
            await asyncio.sleep(0.05 if self.controlled_by is connection else 0.25)

    async def _report_screen(self, connection):
        last = None
        while True:
            size = self.backend.screen()[2:]
            if size != last and min(size) > 0:
                last = size
                connection.send("screen", w=size[0], h=size[1])
            await asyncio.sleep(2)

    # Files and clipboard

    def connections(self):
        return self.sessions

    def peer_name(self, id_):
        return self.config["hosts"][id_]["name"] if id_ in self.sessions else None

    async def open_channel(self, id_, channel):
        host = self.config["hosts"][id_]
        connection = await self._connect(host["address"], host["port"])
        try:
            await self._authenticate(connection, host, channel)
            if channel == "sound":
                await self.engine.hurry(connection)
        except BaseException:
            await connection.close()
            raise
        return connection

    async def deliver(self, transfer, target, read):
        connection = await self.open_channel(target, "files")
        try:
            connection.send("put", purpose=transfer.purpose, name=transfer.name, size=transfer.size)
            await self.engine.transfers.send(connection, transfer, read)
        finally:
            await connection.close()

    async def _collect(self, id_, offer):
        """Fetch something the host has offered."""
        try:
            connection = await self.open_channel(id_, "files")
        except NETWORK_ERRORS:
            return  # the host notices that nobody came
        try:
            connection.send("fetch", id=offer)
            header = await connection.expect("file")
            image = await self.engine.transfers.receive(connection, header, self.config["hosts"][id_]["name"])
            if image:
                await self.engine.receive_clip(("image", image), id_)
        except ProtocolError as e:
            connection.send("error", message=str(e))
        except NETWORK_ERRORS:
            pass
        finally:
            await connection.close()

    # Received input

    async def _handle(self, id_, connection, m):
        kind = m["t"]
        try:
            if kind != "move":
                self._arrive()  # keep the order
            if self.controlled_by is connection and kind in ("move", "button", "scroll", "key"):
                self._last_input = time.monotonic()
            if kind == "enter":
                self._last_input = time.monotonic()
                self._release()
                self.controlled_by = connection
                self._move(m)
            elif kind == "clip":
                await self.engine.receive_clip(("text", m["text"]), id_)
            elif kind == "offer":
                self.engine.spawn(self._collect(id_, m["id"]))
            elif kind in ("sound", "volume", "stream", "output"):
                if kind == "sound":
                    self._take_looks(id_, m["view"]["computers"])
                self.sound.handle(id_, connection, m)
            elif kind == "echo":
                connection.send("echo", at=m["at"])
            elif kind == "error":
                raise ProtocolError(str(m.get("message"))[:200])
            elif self.controlled_by is not connection:
                return  # ping, or input from a host that is not in control
            elif kind == "move":
                if self.buttons:  # a drag may be a drawing, so follow it exactly
                    self._move(m)
                    return
                # Several arrive at once after a delay on the network. All that are here are
                # read before the loop gets to _arrive, so only the latest is used.
                if self._target is None:
                    self.engine.loop.call_soon(self._arrive)
                self._target = int(m["x"]), int(m["y"])
            elif kind == "button":
                self._button(m["name"], bool(m["down"]))
            elif kind == "scroll":
                self.backend.scroll(m["dx"], m["dy"])
            elif kind == "key":
                self._key(m["name"], bool(m["down"]))
            elif kind == "leave":
                self._release()
        except (KeyError, TypeError, ValueError) as e:
            raise ProtocolError("malformed message") from e

    def _arrive(self):
        if self._target:
            (x, y), self._target = self._target, None
            self._move({"x": x, "y": y})

    def _move(self, m):
        now = time.monotonic()
        if now - self._measured > 0.5:  # asking every time is slow
            self._screen, self._measured = self.backend.screen(), now
        left, top, _, _ = self._screen
        self.backend.move(left + m["x"], top + m["y"])

    def _button(self, name, down):
        (self.buttons.add if down else self.buttons.discard)(name)
        self.backend.button(name, down)

    def _key(self, name, down):
        (self.keys.add if down else self.keys.discard)(name)
        self._stop_repeat()
        self.backend.key(name, down)
        if down and not self.backend.autorepeats and name not in MODIFIER_KEYS and name != "CapsLock":
            self._repeat = self.engine.loop.call_later(0.4, self._repeat_key, name)

    def _repeat_key(self, name):
        self.backend.key(name, True)
        self._repeat = self.engine.loop.call_later(0.033, self._repeat_key, name)

    def _stop_repeat(self):
        if self._repeat:
            self._repeat.cancel()
            self._repeat = None

    def _release(self):
        """Let go of everything so nothing stays stuck when control ends."""
        self._stop_repeat()
        for name in self.keys:
            self.backend.key(name, False)
        for name in self.buttons:
            self.backend.button(name, False)
        self.keys.clear()
        self.buttons.clear()
        self.controlled_by = None


class _Listener(asyncio.DatagramProtocol):
    """Collects hosts announcing themselves on the local network."""

    def __init__(self, guest):
        self.guest = guest

    def datagram_received(self, data, address):
        try:
            m = json.loads(data)
            if m["sidestep"] != protocol.VERSION or m["id"] == self.guest.config["id"]:
                return
            entry = {"name": str(m["name"])[:64], "port": int(m["port"]),
                     "address": address[0], "seen": time.monotonic()}
        except (ValueError, KeyError, TypeError):
            return
        found = self.guest.found
        if str(m["id"]) in found or len(found) < 50:
            found[str(m["id"])[:64]] = entry
