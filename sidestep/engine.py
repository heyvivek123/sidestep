"""Runs the host or guest role on a background event loop.

Everything here lives on one asyncio loop. Other threads only reach it through
call_soon_threadsafe (captured input) and Engine.do (commands from the window).
"""

import asyncio
import base64
import contextlib
import io
import itertools
import json
import math
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque

from . import __version__, audio, autostart, light, looks, network, protocol, security
from .config import GRID, free_spot, pick_look
from .copied import Copied
from .handover import Handover, HandoverError
from .keymap import SWAP_CTRL_META
from .looks import is_look, is_own
from .power import Power
from .protocol import Connection, ProtocolError
from .scenes import SceneError, Scenes
from .screens import ScreenError, Screens
from .second import SINCE, LentScreen, SecondScreen, all_screens, main_screen
from .webcam import Webcam
from .sound import ROUTES, GuestSound, HostSound
from .transfers import MAX_IMAGE, Offer, Transfers, check_files
from .updates import Updates, number

NETWORK_ERRORS = (OSError, EOFError, TimeoutError, ProtocolError)
PAIRING_SECONDS = 300
SCROLL_STEP = 3  # what a Mac scrolls by one pixel, of the 120 in a notch of a wheel
SNIP = 60  # seconds for a screenshot, after which a click goes back to the other computer all the same
PAIRING_ATTEMPTS = 5
DIRECTIONS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
MODIFIER_KEYS = {side + end for side in ("Control", "Shift", "Alt", "Meta") for end in ("Left", "Right")}
CORNER = 48  # pixels
INSET = 4  # pixels from the edge, where the cursor comes in
AWAY = 40  # pixels from the edge it came in by, from where the cursor may go back as quickly as anywhere else
GO_BACK = 0.5  # seconds at that edge until then, as a hand that has just pushed often springs back a little
OWN = ("clipboard", "share_screen", "auto_update")  # up to each computer
SWITCHES = (*OWN, "keep_awake", "lock_together", "stay_full_screen", "ignore_corners", "edge_light")
DESK_SETTINGS = (*SWITCHES[len(OWN):], "edge_delay_ms")  # decided by the host for all of them
# What a computer may ask its host to do, so that both windows can do the same.
SHARED = ("set_main", "move_device", "set_device", "set_look", "switch", "set_locked", "forget_device",
          "start_pairing", "cancel_pairing", "set_setting",
          "set_camera", "set_second_screen", "use_scene", "add_scene", "change_scene", "remove_scene", "save_orb", "remove_orb")
DEVICE_OPTIONS = {
    "speed": lambda v: min(3.0, max(0.25, float(v))),
    "scroll_speed": lambda v: min(5.0, max(0.25, float(v))),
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
        self.on_extend = lambda id_, on: None  # likewise: be a screen of that computer, or stop
        self._tasks = []
        self.transfers = Transfers(self)
        self.updates = Updates(self)
        self.copied = Copied()
        self.screens = Screens(self)
        self.webcam = Webcam(self)
        self.handover = Handover(self)
        # What comes with Rybbon for a shared microphone: "ready" to install, "installing", or "restart" if Windows needs that
        self.cable_setup = "ready" if getattr(backend, "has_cable_setup", lambda: False)() else None
        self._awake = False
        self._commanded = 0.0  # when someone last did something in a window
        self.battery = None  # {"percent", "charging"} where there is one
        self.power = Power(self)
        self._last_clip = None  # ("text", str) or ("image", png bytes)
        self._clip_token = object()
        self._clip_lock = None

    # Lifecycle, called from the main thread

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        asyncio.run_coroutine_threadsafe(self._start_role(), self.loop).result(10)
        if self.updates.app:
            asyncio.run_coroutine_threadsafe(self.updates.watch(), self.loop)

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
        return asyncio.run_coroutine_threadsafe(self.obey(command, args), self.loop).result(30)

    async def obey(self, command, args):
        if command != "state":
            self._commanded = time.monotonic()
        handler = getattr(self, "do_" + command, None) or getattr(self.role, "do_" + command, None)
        if not handler:
            if command not in SHARED or not isinstance(self.role, Guest):
                raise UserError("That action is not available right now.")
            return await self.role.ask(command, args)
        result = handler(**args)
        return await result if asyncio.iscoroutine(result) else result

    def name_of(self, id_):
        """What a computer on the desk is called."""
        desk = self.role.desk() if isinstance(self.role, Guest) else {"devices": [{**d, "id": i} for i, d in self.config["devices"].items()]}
        return next((d["name"] for d in [desk or {}, *(desk or {}).get("devices", [])] if d.get("id") == id_), "Rybbon")

    def bring_back(self):
        """Return the cursor to the main computer, if it can be reached. Does not wait."""
        async def switch():
            with contextlib.suppress(UserError):
                await self.obey("switch", {"id": None})

        asyncio.run_coroutine_threadsafe(switch(), self.loop)

    def light(self, edge, point, look, arriving, tell=False):
        """Light up the edge of this screen where the cursor crosses."""
        if self.power.low:
            return
        left, top, width, height = self.backend.screen()
        if edge in DIRECTIONS and is_look(look) and min(width, height) > 0:
            light.show(self.backend, edge, point or (left + width / 2, top + height / 2), look, arriving, tell)

    def do_show_light(self):
        self.light("left", None, self.config["look"], True, tell=True)

    async def _start_role(self):
        self._clip_lock = self._clip_lock or asyncio.Lock()
        self.role = {"host": Host, "guest": Guest}.get(self.config["role"], lambda e: None)(self)
        if self.role:
            await self.role.start()
            self._tasks = [asyncio.create_task(self._watch_clipboard()), asyncio.create_task(self._watch_battery()),
                           asyncio.create_task(self.webcam.run())]

    async def _stop_role(self):
        tasks, self._tasks = list(self._tasks), []
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.screens.stop()
        if self.role:
            await self.role.stop()
        self.role = None
        self.keep_awake(False)

    async def _watch_battery(self):
        while True:
            self.battery = await asyncio.to_thread(self.backend.battery)
            await asyncio.sleep(60)

    def keep_awake(self, on):
        if on != self._awake:
            self._awake = on
            self.backend.keep_awake(on)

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
            "battery": self.battery,
            "power": self.power.view(),
            "address": lan_address(),
            "port": self.config["port"],
            **{key: self.config[key] for key in SWITCHES},
            "appearance": self.config["appearance"],
            "autostart": autostart.is_enabled(),
            "edge_delay_ms": self.config["edge_delay_ms"],
            "transfers": self.transfers.state(),
            "copied": self.copied.state(),
            "watched_by": sorted(set(self.screens.watched_by.values())),
            "update": self.updates.state(),
            "cable": audio.CABLES,
            "cable_setup": self.cable_setup,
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

    def do_install_cable(self):
        """Install it on this computer. Windows asks the person first."""
        if self.cable_setup != "ready":
            raise UserError("Restart this computer first." if self.cable_setup == "restart" else "It cannot be installed from here.")
        self.cable_setup = "installing"
        self._installing = asyncio.create_task(self._install_cable())

    async def _install_cable(self):
        done = False
        try:
            done = await asyncio.to_thread(self.backend.install_cable)
        finally:
            self.cable_setup = "restart" if done and not await asyncio.to_thread(audio.has_cable) else "ready"

    def do_fix_problem(self):
        self.backend.fix_problem()

    def do_set_name(self, name):
        name = str(name).strip()[:40]
        if not name:
            raise UserError("Enter a name for this computer.")
        self.config["name"] = name
        if isinstance(self.role, Guest):
            self.role.renamed()

    def do_set_setting(self, key, value):
        if key in DESK_SETTINGS and isinstance(self.role, Guest):
            return self.role.ask("set_setting", {"key": key, "value": value})
        if key in SWITCHES:
            self.config[key] = bool(value)
            if key == "clipboard" and not value:
                self.copied.clear()
            if key == "share_screen" and not value:
                self.screens.hide()
            if isinstance(self.role, Host):
                self.role.settings_changed()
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

    def do_set_power(self, changes):
        """When this computer saves energy. Each has its own choice."""
        try:
            self.power.change(changes)
        except (TypeError, ValueError) as e:
            raise UserError(str(e)) from None

    # Updates

    async def do_check_updates(self):
        if self.updates.status == "idle":
            try:
                await self.updates.check()
            except Exception as e:
                if not self.updates.error:
                    raise UserError("Rybbon could not look for updates. Try again.") from e

    def do_update(self):
        self.update_all()

    def update_all(self, by_itself=False):
        """Update every connected computer along with this one, as they have to match."""
        if self.role:
            for connection in self.role.connections().values():
                connection.send("update", by_itself=by_itself)
        self.updating()

    def asked_to_update(self, m):
        """By another computer. One that does so by itself must not interrupt anything here."""
        if m.get("by_itself") and (not self.config["auto_update"] or self.updates.failed or self.in_use()):
            return
        self.updating()

    def in_use(self):
        """Whether a restart would be noticed. Not for anything that only waits, such as an open connection."""
        role = self.role
        if time.monotonic() - self._commanded < 60 or self.transfers.busy() or self.screens.in_use():
            return True
        return bool(role and (role.in_use() or any(any(scope.recent()) for scope in role.sound.scopes.values())))

    def updating(self):
        """Begin, here or because another computer did."""
        self._update = self.loop.create_task(self.updates.install())  # goes on if the role changes

    def waves(self):
        """What the sound routes have just carried, for the window to draw. Call from any thread."""
        role = self.role
        if not role:
            return {}
        return {name: base64.b64encode(role.sound.scopes[what].recent()).decode() for name, what in ROUTES.items()}

    # Files

    def send_file(self, target, name, size, read, files=None):
        """Send a file read with the blocking function read(n), or a folder of files. Call from any thread."""
        async def send():
            if not self.role:
                raise UserError("Choose what this computer does first.")
            peer = self.role.peer_name(target)
            if not peer:
                raise UserError("That computer is not connected.")
            if files is not None:
                check_files(files, size)
                if number(self.role.version(target)) < (0, 9):
                    raise UserError(f"Update Rybbon on {peer} first. Its version cannot receive folders.")
            transfer = self.transfers.add("file" if files is None else "folder", name, size, peer, False, files)
            transfer.other = target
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

    def do_pause_transfer(self, id, on):
        """Hold a file that is on its way, on either computer, or let it go on."""
        transfer = self._under_way(id)
        if transfer.incoming and not _newer(self.role and self.role.version(transfer.other), (0, 23)):
            raise UserError(f"Update Rybbon on {transfer.peer} first. Its version cannot pause.")
        transfer.going.clear() if on else transfer.going.set()
        self._tell(transfer, "pause" if on else "continue")

    def do_stop_transfer(self, id):
        transfer = self._under_way(id)
        self._tell(transfer, "stop")
        transfer.stop("Stopped.")

    def _under_way(self, id):
        transfer = self.transfers.find(id)
        if not transfer or transfer.status != "active":
            raise UserError("That file is not on its way any more.")
        return transfer

    def _tell(self, transfer, what):
        """Let the other computer know. One with an older version takes no notice."""
        connection = self.role and self.role.connections().get(transfer.other)
        if connection:
            connection.send("transfer", do=what, sent=not transfer.incoming,
                            id=transfer.theirs if transfer.incoming else transfer.id)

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
                            self.copied.add(clip, self.config["id"])
                            self.share_clip(clip)
                first = False
            await asyncio.sleep(1.5 if self.power.low else 0.6)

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
            self.copied.add(self._last_clip, sender)
        if self.config["role"] == "host":
            self.share_clip(clip, skip=sender)

    async def do_copy_again(self, id):
        clip = self.copied.find(id)
        if not clip:
            raise UserError("That is no longer in the list.")
        async with self._clip_lock:
            self._last_clip = clip
            put = self.backend.set_clipboard if clip[0] == "text" else self.backend.set_image
            await asyncio.to_thread(put, clip[1])
            self.copied.add(clip, self.config["id"])
        if self.role:
            self.share_clip(clip)

    def do_clear_copied(self):
        self.copied.clear()

    def copied_image(self, id_):
        """The picture with that number in the list, small. Call from any thread."""
        return self.copied.preview(id_)

    def spawn(self, coroutine):
        """Run something in the background until it ends or the role changes."""
        task = asyncio.create_task(coroutine)
        self._tasks.append(task)
        task.add_done_callback(lambda t: t in self._tasks and self._tasks.remove(t))


class Monitors:
    """The monitors of a computer. They need not be the same size, nor level."""

    parts = ()  # each as (left, top, width, height), the main one first

    def part(self, x, y):
        """The screen with this point, if it is on one."""
        return next((p for p in self.parts if p[0] <= x < p[0] + p[2] and p[1] <= y < p[1] + p[3]), None)

    def nearest(self, x, y):
        """The screen with this point, or else the closest."""
        away = lambda at, start, size: max(start - at, at - start - size + 1, 0)
        return min(self.parts, key=lambda p: away(x, p[0], p[2]) ** 2 + away(y, p[1], p[3]) ** 2)

    def inside(self, x, y, part=None):
        """The closest point that is on a screen, or on that one."""
        left, top, width, height = part or self.nearest(x, y)
        # Up to the very end of its last pixel, or a slow cursor would never reach the screen next to it.
        return clamp(x, left, left + width - .001), clamp(y, top, top + height - .001)

    def entry(self, direction, fx, fy):
        """Where a cursor going that way comes in, at this part of the whole width or height."""
        dx, dy = DIRECTIONS[direction]
        axis, on, forward = (1, fy, dx > 0) if dx else (0, fx, dy > 0)  # it can be anywhere along this axis
        start, end = min(p[axis] for p in self.parts), max(p[axis] + p[axis + 2] for p in self.parts)
        at, other = start + on * (end - start), 1 - axis
        facing = lambda p: p[other] if forward else -(p[other] + p[other + 2])
        there = [p for p in self.parts if p[axis] <= at < p[axis] + p[axis + 2]]
        part = min(there, key=facing) if there else min(self.parts, key=lambda p: max(p[axis] - at, at - p[axis] - p[axis + 2]))
        inside = part[other] + INSET if forward else part[other] + part[other + 2] - 1 - INSET
        return self.inside(*((at, inside) if other else (inside, at)), part)


class Link(Monitors):
    """Host side: one connected guest."""

    def __init__(self, connection, device_id, options, screen, version):
        self.connection, self.id, self.options = connection, device_id, options
        self.measure(screen)
        self.version = version
        self.sound = self.desk = None  # what its window last heard about sound and the desk
        self.battery = None
        self.ready = None  # Future for whether it can become the main computer
        self.delays = deque(maxlen=60)  # milliseconds there and back, newest last

    def speaks(self, wanted):
        return _newer(self.version, wanted)

    def measure(self, message):
        """What it says of its screens. Places are counted from the top left corner of all of them together."""
        self.width, self.height = read_screen(message)
        self.left, self.top = _whole((message.get("x"), message.get("y")), 2) or (0, 0)
        # Each one is (left, top, width, height), the main one first. There can be nothing between them.
        parts = message.get("screens")
        parts = [_whole(part, 4) for part in parts] if isinstance(parts, list) else []
        self.parts = parts if parts and all(map(self._fits, parts)) else [(0, 0, self.width, self.height)]
        self.able = message.get("able") is True  # whether it can have an extra screen
        extra = _whole(message.get("extra"), 4)
        self.extra = extra if extra in self.parts else None  # where that is, while it has one

    def _fits(self, part):
        return part and min(part[:2]) >= 0 and min(part[2:]) > 0 and part[0] + part[2] <= self.width and part[1] + part[3] <= self.height


def _whole(values, count):
    """This many whole numbers as they came from another computer, or None."""
    good = isinstance(values, (list, tuple)) and len(values) == count and all(type(v) is int and abs(v) < 100_000 for v in values)
    return tuple(values) if good else None


def _newer(version, wanted):
    """Whether a version such as "0.11.0" is at least this one."""
    try:
        return tuple(map(int, version.split("."))) >= wanted
    except (AttributeError, ValueError):
        return False


def read_battery(battery):
    if not isinstance(battery, dict) or type(battery.get("percent")) is not int:
        return None
    return {"percent": clamp(battery["percent"], 0, 100), "charging": bool(battery.get("charging"))}


def read_screen(message):
    w, h = message.get("w"), message.get("h")
    if not all(isinstance(v, int) and 0 < v < 100_000 for v in (w, h)):
        raise ProtocolError("bad screen size")
    return w, h


class Host:
    """The computer with the mouse and keyboard."""

    def __init__(self, engine):
        self.engine, self.config, self.backend = engine, engine.config, engine.backend
        for device in self.config["devices"].values():
            device.setdefault("scroll_speed", 1.0)  # not there before 0.21.2
        self.links = {}
        self.active = None  # Link receiving input; None while input stays here
        self.x = self.y = 0.0  # cursor position on the active guest
        self._scrolled = [0.0, 0.0]  # what is left of it, too little to send yet
        self.keys, self.buttons = set(), set()
        self.locked = False
        self.scenes = Scenes(self)
        self.code = None
        self.error = None
        self.sound = HostSound(self)
        self.second = SecondScreen(self)
        self.engine.webcam.said.clear()
        self.offers = {}  # transfer id -> Offer waiting for its guest
        self._server = None
        self.notice = None  # why the cursor last had to come back
        self._recaptures = []  # when capturing had to be started again
        self._cursor = self._cursor_was = None
        self._own = Monitors()  # of this computer
        self._measured = 0.0  # when they were last measured
        self._room = self._moved = 0  # pixels to the nearest edge; when the cursor last moved
        self._crossing = None  # (direction, timer) while pushing against an edge
        self._way_back = None  # the edge the cursor has just come in by
        self._tasks = []
        self._handlers = set()
        self._stop_shortcuts = lambda: None

    async def start(self):
        try:
            self._server = await asyncio.start_server(
                self._accept, "0.0.0.0", self.config["port"],
                ssl=security.server_context(self.engine.certificate), ssl_handshake_timeout=10)
        except OSError:
            self.error = (
                f"Port {self.config['port']} is in use. Close the other program using it, "
                "then restart Rybbon.")
            return
        self._tasks = [asyncio.create_task(self._watch_edges()), asyncio.create_task(self._announce()),
                       asyncio.create_task(self._watch_lock()), asyncio.create_task(self._share_desk())]
        self._stop_shortcuts = self.backend.watch_shortcuts(
            lambda digit: self.engine.loop.call_soon_threadsafe(self._shortcut, digit))
        self.sound.start()
        await self.second.start()

    async def stop(self):
        self._go_local()
        await self.second.stop()
        self._cancel_crossing()
        self._stop_shortcuts()
        await self.sound.stop()
        for task in [*self._tasks, *self._handlers]:
            task.cancel()
        if self._server:
            self._server.close()
        await asyncio.gather(*self._tasks, *self._handlers, return_exceptions=True)

    def state(self):
        return {
            "error": self.error or self.notice or self.engine.handover.notice(),
            "code": self._code(None),
            "locked": self.locked,
            "active": self.active.id if self.active else None,
            **self.scenes.state(),
            "orbs": self.config["orbs"],
            "camera": self.camera(),
            "second": self.second.view(),
            "devices": [
                {
                    "id": id_, "name": d["name"], "os": d["os"], "x": d["x"], "y": d["y"],
                    "look": d["look"], "online": id_ in self.links,
                    "version": self.version(id_),
                    "battery": self.links[id_].battery if id_ in self.links else None,
                    "delays": list(self.links[id_].delays) if id_ in self.links else [],
                    **{key: d[key] for key in DEVICE_OPTIONS},
                }
                for id_, d in self.config["devices"].items()
            ],
        }

    def desk(self, link):
        """The state that the window of a connected computer shows too."""
        state = self.state()
        return {
            **{key: self.config[key] for key in ("id", "name", "look", *DESK_SETTINGS)},
            **{key: state[key] for key in ("locked", "active", "devices", "orbs", "scenes", "scene", "camera", "second")},
            "os": self.backend.os_name, "address": lan_address(), "code": self._code(link.id),
            "battery": self.engine.battery,
        }

    async def _share_desk(self):
        while True:
            for link in list(self.links.values()):
                self._show_desk(link)
            await asyncio.sleep(0.3)

    def _show_desk(self, link):
        desk = self.desk(link)
        if desk != link.desk:
            link.desk = desk
            link.connection.send("desk", desk=desk)

    async def _obey(self, link, m):
        """Do what was asked in the window of a connected computer."""
        command, args, problem = m.get("command"), m.get("args"), None
        try:
            if command not in SHARED or not isinstance(args, dict):
                raise ProtocolError("malformed message")
            if command == "set_setting" and args.get("key") not in DESK_SETTINGS:
                raise ProtocolError("malformed message")
            if command == "start_pairing":
                args = {"by": link.id}
            await self.engine.obey(command, args)
        except (UserError, ProtocolError) as e:
            problem = str(e)
        except (KeyError, TypeError, ValueError, OverflowError):
            problem = "That is not possible right now."
        self._show_desk(link)  # first, so that its window never shows the old state again
        link.connection.send("done", n=m.get("n"), problem=problem)

    # Commands

    def do_start_pairing(self, by=None):
        self.code = {
            "by": by,  # the computer whose window shows it, or None for this one
            "value": security.new_code(),
            "expires": time.monotonic() + PAIRING_SECONDS,
            "attempts": PAIRING_ATTEMPTS,
        }

    def do_cancel_pairing(self):
        self.code = None

    async def do_set_main(self, id):
        """Have another computer be the main one, with its own mouse and keyboard."""
        if id not in self.links:
            raise UserError("That computer is not connected.")
        try:
            await self.engine.handover.give(self, self.links[id])
        except HandoverError as e:
            raise UserError(str(e)) from None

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
        if not is_look(look):
            raise UserError("Unknown gradient.")
        computers = {None: self.config, **self.config["devices"]}
        chosen = computers[None if id == self.config["id"] else id]
        for computer in computers.values():
            if computer is not chosen and computer["look"] == look:
                computer["look"] = chosen["look"]
        chosen["look"] = look
        self.config.save()

    def do_save_orb(self, id, name, look):
        """Keep an orb that somebody made, or what they changed about one. Whatever wears it changes along."""
        name, orbs = str(name).strip()[:40] or "My orb", self.config["orbs"]
        if not is_own(look) or not isinstance(id, str) or not 0 < len(id) <= 40:
            raise UserError("That orb could not be saved. Try again.")
        old, fresh = next((o for o in orbs if o["id"] == id), None), {"id": id, "name": name, "look": look}
        if not old and len(orbs) >= looks.MOST:
            raise UserError(f"There is room for {looks.MOST} orbs. Delete one first.")
        self.config["orbs"] = [fresh if o is old else o for o in orbs] if old else [*orbs, fresh]
        if old:
            self._change_look(old["look"], lambda used: look)

    def do_remove_orb(self, id):
        """Whatever wears it gets one of Rybbon's own."""
        old = next((o for o in self.config["orbs"] if o["id"] == id), None)
        if not old:
            raise UserError("That orb is no longer there.")
        self.config["orbs"] = [o for o in self.config["orbs"] if o is not old]
        self._change_look(old["look"], pick_look)

    def _change_look(self, old, new):
        """new: gives the next one for those that are used already."""
        if any(o["look"] == old for o in self.config["orbs"]):
            return  # there is another one just like it
        for group in ([self.config.data, *self.config["devices"].values()], self.config["scenes"] or []):
            for one in group:
                if one["look"] == old:
                    one["look"] = new([other["look"] for other in group])
        self.config.save()

    def camera(self):
        return self.engine.webcam.host_view()

    def main_connection(self):
        return None

    def do_set_camera(self, changes):
        try:
            self.engine.webcam.change(changes)
        except ProtocolError as e:
            raise UserError(str(e)) from None

    def do_set_second_screen(self, id, on):
        """Have a computer be one more screen of this one, or with the id of this one, have it be a screen of a guest."""
        link = self.links.get(id)
        if not on:
            if self.second.id == id:
                self.second.end()
        elif id == self.config["id"]:
            able = [l for l in self.links.values() if l.able]
            if not able:
                raise UserError("No computer that is connected can use this one as a screen. It may need the newest Rybbon.")
            self.second.turn_around(self.active if self.active in able else able[0])
        elif not self.second.extra:
            raise UserError("That needs a Windows PC or a Mac as the main computer.")
        elif not link:
            raise UserError("That computer is not connected.")
        elif not link.speaks(SINCE):
            raise UserError(f"{link.options['name']} needs the newest Rybbon first.")
        else:
            self.second.turn(link)

    def screen_closed(self, id_):
        """The person has closed the window that was a screen of a guest."""
        if self.second.of == id_:
            self.second.end()

    async def do_forget_device(self, id):
        self.config["devices"].pop(id, None)
        self.config.save()
        if id in self.links:
            await self._drop(self.links[id])
        self.sound.update()

    def do_switch(self, id=None):
        if id is None:
            self._come_back()
            return
        link = self.links.get(id)
        if not link:
            raise UserError("That computer is not connected.")
        if not self._visit(link):
            raise UserError("Another program is holding the mouse or keyboard. Close any open menu and try again.")

    def _visit(self, link):
        left, top, width, height = link.parts[0]
        return self.go_to_extra(link) if self.second.of == link.id else self._go_to(link, left + width / 2, top + height / 2)

    def _come_back(self):
        """The person wants this computer, so it is no longer a screen of another one either."""
        self._go_local()
        if self.second.covers():
            self.second.end()

    def do_set_locked(self, locked):
        self.locked = bool(locked)

    def _scenes(self, action, *args):
        try:
            action(*args)
        except SceneError as e:
            raise UserError(str(e)) from None

    def do_use_scene(self, id=None):
        self._scenes(self.scenes.use, id)

    def do_add_scene(self, id):
        self._scenes(self.scenes.add, id)

    def do_change_scene(self, id, changes):
        self._scenes(self.scenes.change, id, changes)

    def do_remove_scene(self, id):
        self._scenes(self.scenes.remove, id)

    def _shortcut(self, digit):
        """Ctrl+Alt and 0 locks the cursor where it is, 1 is this computer, and the others follow."""
        others = list(self.config["devices"])
        if digit == 0:
            self.locked = not self.locked
        elif digit == 1:
            self._come_back()
        elif digit - 2 < len(others) and (link := self.links.get(others[digit - 2])):
            self._visit(link)

    # Together with the other computers

    def keep_awake(self):
        self.engine.keep_awake(self.second.covers() or self.config["keep_awake"] and bool(self.links))

    def settings_changed(self):
        self.keep_awake()
        for link in self.links.values():
            link.connection.send("awake", on=self.config["keep_awake"])

    async def _watch_lock(self):
        was = False
        while True:
            await asyncio.sleep(1)
            locked = self.config["lock_together"] and await asyncio.to_thread(self.backend.locked)
            if locked and not was:
                for link in self.links.values():
                    link.connection.send("lock")
            was = locked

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

    def _code(self, by):
        return self.code["value"] if self._pairing_open() and self.code["by"] == by else None

    def _pairing_open(self):
        c = self.code
        return bool(c and c["attempts"] > 0 and time.monotonic() < c["expires"])

    async def _accept(self, reader, writer):
        task = asyncio.current_task()
        self._handlers.add(task)
        connection = Connection(reader, writer)
        link = None
        try:
            id_, channel, version = await self._handshake(connection)
            if channel == "files":
                await self._serve_files(connection, id_)
            elif channel == "sound":
                await self.engine.hurry(connection)
                await self.sound.serve(connection, id_)
            elif channel == "screen":
                await self.engine.screens.serve(connection, id_)
            else:
                await self.engine.hurry(connection)
                link = await self._connect_link(connection, id_, version)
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
            raise ProtocolError("The two computers run different versions of Rybbon.")
        connection.plain = not _newer(hello.get("app"), looks.SINCE)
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
        connection.send("welcome", proof=security.prove(device["token"], "host", *parts), look=self.config["look"],
                        app=__version__)
        connection.limit = protocol.MAX_MESSAGE
        device["name"], device["os"] = name or device["name"], os_name
        self.config.save()
        return id_, hello.get("channel"), str(hello.get("app", ""))[:20]

    async def _connect_link(self, connection, id_, version):
        screen = await connection.expect("screen")
        read_screen(screen)
        device = self.config["devices"].get(id_)
        if not device:
            raise ProtocolError("not paired")
        if id_ in self.links:  # a reconnect replaces the stale link
            await self._drop(self.links[id_])
        link = self.links[id_] = Link(connection, id_, device, screen, version)
        self.sound.update()
        self.settings_changed()
        self.second.joined(link)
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
        x, y = (previous["x"], previous["y"]) if previous else free_spot(devices)
        used = [self.config["look"], *(d["look"] for d in devices.values())]
        devices[id_] = {
            "look": previous["look"] if previous else pick_look(used),
            "name": name or "Computer", "os": os_name, "token": pairing.token, "x": x, "y": y,
            "speed": 1.0, "scroll_speed": 1.0, "swap_ctrl_meta": False, "invert_scroll": False,
        }
        self.config.save()

    async def _serve(self, link):
        wifi = await asyncio.to_thread(network.CalmWifi)
        pinger = asyncio.create_task(protocol.keep_alive(link.connection))
        timer = asyncio.create_task(self._time(link))
        try:
            while True:
                message = await link.connection.receive()
                if message["t"] == "screen":
                    left, top = link.left, link.top
                    link.measure(message)
                    if self.active is link:  # its cursor is where it was, but may be counted from another corner now
                        self.x, self.y = link.inside(self.x + left - link.left, self.y + top - link.top)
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
                elif message["t"] == "ready":
                    if link.ready and not link.ready.done():
                        link.ready.set_result(message)
                elif message["t"] == "transfer":
                    self.engine.transfers.told(link.id, message)
                elif message["t"] == "do":
                    self.engine.spawn(self._obey(link, message))
                elif message["t"] == "battery":
                    link.battery = read_battery(message.get("battery"))
                elif message["t"] == "name":
                    link.options["name"] = str(message.get("name"))[:64] or link.options["name"]
                    self.config.save()
                elif message["t"] == "look":  # from before version 0.10
                    if is_look(message.get("look")):
                        self.do_set_look(message["look"], link.id)
                elif message["t"] == "microphones":
                    self.sound.heard_of(link.id, message.get("names"), message.get("outputs"))
                elif message["t"] == "camera":
                    self.engine.webcam.heard_of(link.id, message)
                elif message["t"] == "output":
                    self.engine.spawn(self._set_output(message.get("id"), message.get("name")))
                elif message["t"] == "update":
                    self.engine.asked_to_update(message)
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
            await asyncio.sleep(5 if self.engine.power.low else 1)
            link.connection.send("echo", at=time.monotonic())

    async def _drop(self, link):
        if self.links.get(link.id) is link:
            del self.links[link.id]
            self.sound.dropped(link)
            self.keep_awake()
        if self.active is link:
            self.second.cursor_lost()
            self._go_local()  # never strand the user on a computer that is gone
        await link.connection.close()

    # Files and clipboard

    def in_use(self):
        return bool(self.active or self._pairing_open())

    def connections(self):
        return {id_: link.connection for id_, link in self.links.items()}

    def peer_name(self, id_):
        return self.config["devices"][id_]["name"] if id_ in self.links else None

    def version(self, id_):
        return self.links[id_].version if id_ in self.links else None

    async def deliver(self, transfer, target, read):
        """Offer something to a guest and wait until it has collected it."""
        offer = self.offers[transfer.id] = Offer(transfer, read, target)
        try:
            self.links[target].connection.send("offer", id=transfer.id)
            async with asyncio.timeout(15):
                while not offer.taken and not offer.finished.done():
                    if transfer.status != "active":
                        raise EOFError
                    await asyncio.sleep(0.02)
            await offer.finished
        finally:
            del self.offers[transfer.id]

    async def reach_screen(self, id_, width, what, video=()):
        """A connection on which another computer shows its screen or camera."""
        link = self.links.get(id_)
        if not link:
            raise ScreenError("It is not connected.")
        try:
            return await self.engine.screens.summon(link, width, what, video)
        except TimeoutError:
            raise ScreenError(f"{link.options['name']} did not answer. It may need the newest Rybbon.") from None

    async def _serve_files(self, connection, id_):
        request = await connection.receive(10)
        if request["t"] == "put":
            name = self.config["devices"][id_]["name"]
            image = await self.engine.transfers.receive(connection, request, name, id_)
            if image:
                await self.engine.receive_clip(("image", image), id_)
            return
        offer = self.offers.get(request.get("id")) if request["t"] == "fetch" else None
        if not offer or offer.target != id_ or offer.taken:
            raise ProtocolError("That file is no longer available.")
        offer.taken = True
        t = offer.transfer
        connection.send("file", **t.header())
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
        # One that is a screen of this computer is reached as such, without leaving it.
        spots = {(l.options["x"], l.options["y"]): l for l in self.links.values() if l.id != self.second.id or self.second.status != "on"}
        if not self.second.covers():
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
                elif not self.locked and self.links and not self.second.covers():
                    self._push(self._local_edge())
                    pause = self._pace()
            except Exception as e:  # one bad moment must not end crossing for good
                log(f"watching the screen edges: {e!r}")
                pause = 0.5
            await asyncio.sleep(pause)

    def _local_edge(self):
        now = time.monotonic()
        if now - self._measured > 0.5:  # asking every time is slow
            self._own.parts, self._measured = all_screens(self.backend), now
        cursor = self._cursor = self.backend.cursor()
        # Neither is known while the computer is locked, asleep or changing displays.
        if not cursor or any(min(part[2:]) <= 0 for part in self._own.parts):
            return None
        return self._way_out(*cursor, self._own)

    def _pace(self):
        """How long until the cursor needs another look: often only where it could cross soon."""
        now = time.monotonic()
        if self._cursor != self._cursor_was:
            self._cursor_was, self._moved = self._cursor, now
        low = self.engine.power.low
        rested = now - self._moved
        if rested > 1:
            return 0.1 if low or rested > 60 else 0.03 if rested < 10 else 0.06
        return 0.008 if self._room < 200 and not low else 0.016

    def _check_capture(self):
        """Take the input back when the system has stopped giving it to us."""
        if self.backend.still_grabbed():
            return
        if not self.backend.cursor() or self.backend.locked():
            log("the screen was locked or a prompt opened; returning")
            self.second.cursor_lost()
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
                "macOS would not let Rybbon hold the mouse, so the cursor came back." if self.backend.os_name == "macos" else
                "Windows would not let Rybbon hold the mouse, so the cursor came back. If a program "
                "running as administrator is open, such as Task Manager, minimise it and try again.")

    def _let_go(self, link):
        """Release what is held on the guest, as we may never see it released here."""
        for name in list(self.buttons):
            self._on_button(link, name, False)
        for name in list(self.keys):
            self._on_key(link, name, False)

    def _way_out(self, x, y, monitors):
        """The edge that the cursor is pressing, if it leads to another computer. In a corner there are two to choose
        from, unless those are ignored."""
        left, top, width, height = monitors.nearest(x, y)
        room = {"left": x - left, "right": left + width - x, "up": y - top, "down": top + height - y}
        self._room = min(room.values())
        if self._way_back and room[self._way_back] > AWAY:
            self._way_back = None
        for edge, (dx, dy) in DIRECTIONS.items():
            # The far edge can sit a fraction of a pixel past the last whole one (macOS).
            if room[edge] >= 1 if edge in ("left", "up") else room[edge] > 1:
                continue
            sides = ("up", "down") if dx else ("left", "right")
            if self.config["ignore_corners"] and min(room[side] for side in sides) < CORNER:
                continue
            if self._neighbour(edge) and not monitors.part(x + 2 * dx, y + 2 * dy):  # or its next monitor is there
                return edge
        return None

    def _push(self, direction):
        """Cross over once the cursor has pressed the same edge for the set delay."""
        if self._crossing and self._crossing[0] == direction:
            return
        self._cancel_crossing()
        if direction and not self.locked:
            delay = max(self.config["edge_delay_ms"] / 1000, GO_BACK if direction == self._way_back else 0)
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
            here, x, y = self.active, self.x, self.y
        else:
            if self._local_edge() != direction:
                return
            if self.backend.locked() or self.config["stay_full_screen"] and self.backend.full_screen():
                return  # the next look at the edge asks again
            here, (x, y) = self._own, self.backend.cursor()
        left, top, width, height = here.nearest(x, y)
        fx, fy = (x - left) / width, (y - top) / height
        if target == "local":
            self._own.parts = all_screens(self.backend)
            self._go_local(self._own.entry(direction, fx, fy), direction)
        else:
            self._go_to(target, *target.entry(direction, fx, fy), direction)

    @staticmethod
    def side_of(link):
        """The side of a guest that faces this computer."""
        x, y = link.options["x"], link.options["y"]
        if abs(x) >= abs(y):
            return "left" if x > 0 else "right"
        return "up" if y > 0 else "down"

    def _towards(self, link):
        """The side of the screen with the cursor that faces another computer, or this one for None."""
        a, b = (computer.options if computer else {"x": 0, "y": 0} for computer in (self.active, link))
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        if abs(dx) >= abs(dy):
            return "right" if dx > 0 else "left"
        return "down" if dy > 0 else "up"

    def _glow(self, edge, look):
        """What a guest needs to know to light up its edge, if it should."""
        return {"edge": edge, "look": look} if self.config["edge_light"] else None

    def _shine(self, edge, point, look, arriving):
        if self.config["edge_light"]:
            self.engine.light(edge, point, look, arriving)

    def _go_to(self, link, x, y, edge=None, quiet=False):
        """edge: the side the cursor leaves by, when it was pushed there. quiet: without the light."""
        if self.active is link:
            return True
        self._cancel_crossing()
        way_back = light.OPPOSITE.get(edge)
        edge, look = edge or self._towards(link), link.options["look"]
        if self.active:
            self._leave(edge, look)
        else:
            point = self.backend.cursor()
            if not self.backend.grab(self._captured):
                return False
            if not quiet:
                self._shine(edge, point, look, False)
        self.active, self.notice, self._way_back = link, None, way_back
        self.x, self.y = link.inside(x, y)
        link.connection.send("enter", x=int(self.x), y=int(self.y), light=None if quiet else self._glow(light.OPPOSITE[edge], look))
        return True

    def go_to_extra(self, link):
        """This computer is a screen of that guest: put its cursor where the one of this computer is."""
        left, top, width, height = main_screen(self.backend)
        x, y = self.backend.cursor() or (left + width / 2, top + height / 2)
        part = link.extra or link.parts[0]
        return self._go_to(link, *link.inside(part[0] + (x - left) / width * part[2], part[1] + (y - top) / height * part[3], part), quiet=True)

    def _leave(self, edge, look, quiet=False):
        self.active.connection.send("leave", light=None if quiet else self._glow(edge, look))
        self.active = None
        self._scrolled = [0.0, 0.0]
        self.keys.clear()
        self.buttons.clear()

    def _go_local(self, position=None, edge=None, quiet=False):
        if not self.active:
            return
        self._cancel_crossing()
        self._way_back = light.OPPOSITE.get(edge)
        edge = edge or self._towards(None)
        self._leave(edge, self.config["look"], quiet)
        self.backend.ungrab()
        self._own.parts = all_screens(self.backend)
        left, top, width, height = self._own.parts[0]
        # Down to whole pixels, as those left of or above the main monitor are below zero.
        point = tuple(math.floor(v) for v in self._own.inside(*position or (left + width / 2, top + height / 2)))
        self.backend.warp(*point)
        if not quiet:
            self._shine(light.OPPOSITE[edge], point, self.config["look"], True)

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
        self.x, self.y = link.inside(x, y, link.part(x, y) or link.nearest(self.x, self.y))
        link.connection.send_motion(int(self.x), int(self.y))
        self._push(None if self.buttons else self._way_out(self.x, self.y, link))

    def _on_button(self, link, name, down):
        (self.buttons.add if down else self.buttons.discard)(name)
        link.connection.send("button", name=name, down=down)

    def _on_scroll(self, link, dx, dy):
        speed = link.options["scroll_speed"] * (-1 if link.options["invert_scroll"] else 1)
        total = [left + moved * speed for left, moved in zip(self._scrolled, (dx, dy))]
        whole = [round(v / SCROLL_STEP) * SCROLL_STEP for v in total]
        self._scrolled = [v - sent for v, sent in zip(total, whole)]
        if any(whole):
            link.connection.send("scroll", dx=whole[0], dy=whole[1])

    def _on_key(self, link, name, down):
        if down == (name in self.keys):
            return  # auto-repeat; the guest repeats held keys by itself
        (self.keys.add if down else self.keys.discard)(name)
        if name == "Escape" and down and self._holding("Control") and self._holding("Alt"):
            self._come_back()
            return
        if name.startswith("Digit") and down and self._holding("Control") and self._holding("Alt"):
            self._shortcut(int(name[-1]))
            return
        if down and self.second.of == link.id and self._asks_for_snip(name):
            self._snip(link)
            return
        if link.options["swap_ctrl_meta"]:
            name = SWAP_CTRL_META.get(name, name)
        link.connection.send("key", name=name, down=down)

    def _asks_for_snip(self, name):
        """Whether these are the keys that take a screenshot of this computer."""
        return hasattr(self.backend, "snip") and (
            name == "PrintScreen" or name == "KeyS" and self._holding("Meta") and self._holding("Shift"))

    def _snip(self, link):
        """Take a screenshot of this screen while it is one of a guest. That guest does not show there what its own
        screenshots look like while a part is chosen, so this computer does it, with its own mouse and keyboard."""
        x, y, width, height = link.extra or link.parts[0]
        own = main_screen(self.backend)
        self._go_local((own[0] + (self.x - x) / width * own[2], own[1] + (self.y - y) / height * own[3]), quiet=True)
        self.engine.spawn(self._after_snip(link, self.backend.snip()))

    async def _after_snip(self, link, done):
        """Back to the guest, unless the person has gone somewhere else by then."""
        end = time.monotonic() + SNIP
        while time.monotonic() < end and not done():
            await asyncio.sleep(.1)
            if self.active or self.second.of != link.id:
                return
        if not self.active and self.second.of == link.id and self.links.get(link.id) is link:
            self.go_to_extra(link)

    def _holding(self, modifier):
        return modifier + "Left" in self.keys or modifier + "Right" in self.keys


class Guest:
    """A computer controlled by a host."""

    def __init__(self, engine):
        self.engine, self.config, self.backend = engine, engine.config, engine.backend
        self.sound = GuestSound(self)
        self.found = {}  # id -> name, address, port, seen
        self.sessions = {}  # host id -> Connection
        self.desks = {}  # host id -> what its window shows, while connected
        self._asked = {}  # number -> Future for the answer of a host
        self._numbers = itertools.count()
        self.versions = {}  # host id -> which Rybbon it runs
        self.awake = set()  # hosts that ask this computer not to sleep, and "screen" while it is one
        self.extends = None  # the host that this computer is a screen of
        self.second = LentScreen(self)
        self._news = set()  # of the screens, for each host
        self.status = {}  # host id -> message explaining why it is not connected
        self.controlled_by = None
        self.keys, self.buttons = set(), set()
        self._target = self._at = None  # where the cursor goes next, and where it is
        self._last_input = 0.0
        self._screen = None  # all of them together, as the hosts know them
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
        await self.second.stop()

    def state(self):
        now = time.monotonic()
        return {
            "controlled": self.controlled_by is not None,
            "desk": self.desk(),
            "hosts": [
                {"id": id_, "name": h["name"], "look": h["look"], "online": id_ in self.sessions,
                 "version": self.version(id_),
                 "status": self.status.get(id_)}
                for id_, h in self.config["hosts"].items()
            ],
            "found": [
                {"id": id_, "name": f["name"], "address": f["address"], "port": f["port"]}
                for id_, f in self.found.items()
                if now - f["seen"] < 8 and id_ not in self.config["hosts"]
            ],
        }

    def _main(self):
        """The host whose desk the window shows: one that is connected if possible."""
        hosts = [id_ for id_, h in self.config["hosts"].items() if id_ in self.desks or h.get("desk")]
        return next((id_ for id_ in hosts if id_ in self.desks), hosts[0] if hosts else None)

    def desk(self):
        id_ = self._main()
        if id_ in self.desks:
            return {**self.desks[id_], "online": True}
        if not id_:
            return None
        # As it was when that computer was last here.
        host = self.config["hosts"][id_]
        return {**host["desk"], "look": host["look"], "online": False, "locked": False, "active": None, "code": None, "scene": None,
                "battery": None,
                "devices": [{**d, "online": False, "version": None, "battery": None, "delays": []} for d in host["desk"]["devices"]]}

    def _take_desk(self, id_, desk):
        host = self.config["hosts"][id_]
        self.desks[id_] = desk
        old = host.get("instead")
        if old and any(d["id"] == old and d["online"] for d in desk["devices"]):  # that change of the main computer is done
            del host["instead"]
            self.engine.spawn(self.do_forget_host(old))
        passing = ("camera", "second", "online", "version", "battery", "delays", "locked", "active", "code", "address", "scene")
        lasting = {k: v for k, v in desk.items() if k not in passing}
        lasting["devices"] = [{k: v for k, v in d.items() if k not in passing} for d in desk["devices"]]
        name = str(desk["name"])[:64]
        if (host.get("desk"), host["name"]) != (lasting, name):
            host["desk"], host["name"] = lasting, name
            self.config.save()

    def camera(self):
        return (self.desks.get(self._main()) or {}).get("camera")

    def main_connection(self):
        return self.sessions.get(self._main())

    # Commands

    async def ask(self, command, args):
        """Have the host do something, as its own window would."""
        id_ = self._main()
        connection = self.sessions.get(id_)
        if not connection:
            name = self.config["hosts"][id_]["name"] if id_ else "Your main computer"
            raise UserError(f"{name} is not connected. Open Rybbon there first.")
        n = next(self._numbers)
        answer = self._asked[n] = self.engine.loop.create_future()
        connection.send("do", n=n, command=command, args=args)
        try:
            async with asyncio.timeout(5):
                problem = await answer
        except TimeoutError:
            raise UserError(f"{self.config['hosts'][id_]['name']} did not answer. Try again.") from None
        finally:
            del self._asked[n]
        if problem:
            raise UserError(str(problem)[:300])

    def renamed(self):
        for connection in self.sessions.values():
            connection.send("name", name=self.config["name"])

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
                "that the other computer's firewall allows Rybbon.") from None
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
                        name=self.config["name"], os=self.backend.os_name, pair=pair, channel=channel, app=__version__)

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
                        "This computer was removed there. Remove it here too, then connect again with a new code."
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
        host_id = next((id_ for id_, h in self.config["hosts"].items() if h is host), None)
        self.versions[host_id] = str(welcome.get("app", ""))[:20]
        look = self._host_look(welcome, host)
        if look != host["look"]:
            host["look"] = look
            self.config.save()

    async def do_set_look(self, look, id=None):
        """The host decides, so that this computer looks the same everywhere."""
        await self.ask("set_look", {"look": look, "id": id or self.config["id"]})

    def _take_looks(self, id_, computers):
        """Follow gradients chosen on the host."""
        looks = {c["id"]: c for c in computers}
        host, own = self.config["hosts"][id_], looks[self.config["id"]]["look"]
        look = self._host_look(looks[id_], host)
        if is_look(own) and (own, look) != (self.config["look"], host["look"]):
            host["look"] = look
            self.config["look"] = own

    def _host_look(self, message, host=None):
        """The gradient a host uses for itself, unless another host here already has it."""
        used = [h["look"] for h in self.config["hosts"].values() if h is not host]
        look = message.get("look")
        if is_look(look) and look not in used:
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
                self.desks.pop(id_, None)
                await self.sound.closed(id_)
                self._stay_up(id_, False)
                self.engine.loop.call_later(10, lambda: id_ in self.sessions or self.extend(id_, False))
            if self.controlled_by is connection:
                self._release()
            await connection.close()

    async def _stay_awake(self, connection):
        """Wi-Fi dozes between messages to save power, which delays the next movement by up
        to 100 ms. Saying something often keeps it awake while this computer is in use."""
        while True:
            enough = 5 if self.engine.power.low else 30  # seconds after the last movement
            used = self.controlled_by is connection and time.monotonic() - self._last_input < enough
            if used:
                connection.send("ping")
            await asyncio.sleep(0.05 if used else 0.25)

    async def _report_screen(self, connection):
        last = battery = None
        news = asyncio.Event()
        self._news.add(news)
        try:
            while True:
                screen = self.backend.screen()
                about = self._screens(screen)
                if about != last and min(screen[2:]) > 0:
                    last, self._screen = about, screen
                    connection.send("screen", **about)  # the host expects this first
                if last and battery != self.engine.battery:
                    battery = self.engine.battery
                    connection.send("battery", battery=battery)
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(2):
                        await news.wait()
                    news.clear()
                    last = None
        finally:
            self._news.discard(news)

    def _screens(self, whole):
        """What the host has to know of the screens here, see Link.measure."""
        left, top, width, height = whole
        place = lambda area: [int(area[0] - left), int(area[1] - top), int(area[2]), int(area[3])]
        extra = self.second.area
        return {"w": width, "h": height, "x": int(left), "y": int(top), "able": self.second.able(), "extra": extra and place(extra),
                "screens": [place(area) for area in getattr(self.backend, "screens", lambda: ())()]}

    def screen_changed(self, extra):
        """There is an extra screen now, or it is somewhere else, or it is gone."""
        self._stay_up("extra", extra)
        for news in self._news:
            news.set()

    # Files and clipboard

    def in_use(self):
        return self.controlled_by is not None

    def connections(self):
        return self.sessions

    def peer_name(self, id_):
        return self.config["hosts"][id_]["name"] if id_ in self.sessions else None

    def version(self, id_):
        return self.versions.get(id_) if id_ in self.sessions else None

    def _stay_up(self, id_, on):
        (self.awake.add if on else self.awake.discard)(id_)
        self.engine.keep_awake(bool(self.awake))

    def extend(self, id_, on):
        """Be a screen of that computer, or stop."""
        if on != (self.extends == id_):
            if on or self.extends == id_:
                self._stay_up("screen", on)
                self.extends = id_ if on else None
                self.engine.on_extend(id_, on)

    def screen_closed(self, id_):
        """The person has closed the window that was a screen."""
        if self.extends == id_:
            self.extend(id_, False)
            self.engine.spawn(self._say_closed())

    async def _say_closed(self):
        with contextlib.suppress(UserError):
            await self.ask("set_second_screen", {"id": self.config["id"], "on": False})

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

    async def reach_screen(self, id_, width, what, video=()):
        """A connection on which another computer shows its screen or camera, by way of the host if it is another guest."""
        host = self._main()
        if host not in self.sessions:
            raise ScreenError("It is not connected.")
        if not _newer(self.versions.get(host), (0, 11)):
            raise ScreenError(f"{self.config['hosts'][host]['name']} needs the newest Rybbon first.")
        connection = await self.open_channel(host, "screen")
        connection.send("watch", of=id_, width=width, what=what, video=video)
        return connection

    async def _show_screen(self, id_, m):
        """A host wants to see this screen."""
        connection = None
        try:
            connection = await self.open_channel(id_, "screen")
            connection.send("showing", id=m["id"])
            await self.engine.screens.show(connection, m["width"], self.config["hosts"][id_]["name"], m.get("what"), m.get("video"), id_)
        except (*NETWORK_ERRORS, ProtocolError):
            pass  # nobody looks any more, or the other side tries again
        finally:
            if connection:
                await connection.close()

    async def deliver(self, transfer, target, read):
        connection = await self.open_channel(target, "files")
        try:
            connection.send("put", **transfer.header())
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
            image = await self.engine.transfers.receive(connection, header, self.config["hosts"][id_]["name"], id_)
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
                self._shine(m, True)
            elif kind == "clip":
                await self.engine.receive_clip(("text", m["text"]), id_)
            elif kind == "offer":
                self.engine.spawn(self._collect(id_, m["id"]))
            elif kind == "transfer":
                self.engine.transfers.told(id_, m)
            elif kind in ("sound", "volume", "stream", "output"):
                if kind == "sound":
                    self._take_looks(id_, m["view"]["computers"])
                self.sound.handle(id_, connection, m)
            elif kind == "show":
                self.engine.spawn(self._show_screen(id_, m))
            elif kind == "desk":
                self._take_desk(id_, m["desk"])
            elif kind == "done":
                answer = self._asked.get(m["n"])
                if answer and not answer.done():
                    answer.set_result(m["problem"])
            elif kind == "ready":
                self.engine.handover.answer(connection)
            elif kind == "take":
                self.engine.handover.take(id_, m)
            elif kind == "follow":
                self.engine.handover.follow(self, id_, m)
            elif kind == "extend":
                self.extend(id_, bool(m["on"]))
            elif kind == "lend":
                self.second.turn(id_, m)
            elif kind == "awake":
                self._stay_up(id_, bool(m["on"]))
            elif kind == "lock":
                self.backend.lock()
            elif kind == "update":
                self.engine.asked_to_update(m)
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
                self._shine(m, False)
                self._release()
        except (KeyError, TypeError, ValueError) as e:
            raise ProtocolError("malformed message") from e

    def _arrive(self):
        if self._target:
            (x, y), self._target = self._target, None
            self._move({"x": x, "y": y})

    def _move(self, m):
        left, top, _, _ = self._screen or self.backend.screen()
        self._at = left + m["x"], top + m["y"]
        self.backend.move(*self._at)

    def _shine(self, m, arriving):
        if isinstance(m.get("light"), dict):
            self.engine.light(m["light"].get("edge"), self._at, m["light"].get("look"), arriving)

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
