"""Carries sound between computers. The host decides; each end records or plays.

There are two routes: "sound" is what one computer plays, heard on another, and "mic"
is one computer's microphone, used on another. Every stream has its own connection.
"""

import asyncio
import json
import struct
import time
import uuid

from . import audio
from .audio import SoundError
from .protocol import ProtocolError

ROUTES = {"sound": "system", "mic": "mic"}
MOST_QUEUED = 60 * audio.MS  # what is late is dropped rather than delaying the rest
RETRY = 3
LOOK, LOW_LOOK = 4, 20  # seconds between looks for devices, the second while saving energy
GLANCE, LOW_GLANCE = 1, 5  # the same for earphones alone, while the sound follows them
ENDS = ("on", "from", "to")  # what following them changes


def write(connection, data):
    writer = connection.writer
    if not writer.is_closing() and writer.transport.get_write_buffer_size() < MOST_QUEUED:
        for start in range(0, len(data), 40 * audio.MS):
            part = data[start:start + 40 * audio.MS]
            writer.write(struct.pack(">H", len(part)) + part)


async def read(connection):
    size = struct.unpack(">H", await connection.reader.readexactly(2))[0]
    return await connection.reader.readexactly(size)


async def watch_devices(tell, power, follows):
    """Call tell(microphones, outputs) at first and whenever a device comes, goes or changes.
    While follows() says so, earphones are noticed sooner."""
    known = worn = None
    while True:
        found = await asyncio.to_thread(audio.devices)
        if found != known:
            known = found
            tell(*found)
        again = time.monotonic() + (LOW_LOOK if power.low else LOOK)
        while (left := again - time.monotonic()) > 0:
            if not follows():
                await asyncio.sleep(left)
                break
            await asyncio.sleep(min(left, LOW_GLANCE if power.low else GLANCE))
            before, worn = worn, await asyncio.to_thread(audio.earphones)
            if before is not None and worn != before:
                break


# While the sound follows the earphones, a route remembers under "without" how it was before each
# of them went in, the oldest first. Taking them out, in any order, brings that back.

def put_in(route, which, source):
    """The route once earphones are in: which is [computer, name], and source plays."""
    without = [*(kept for kept in route.get("without", []) if kept["in"] != which),
               {"in": which, **{key: route[key] for key in ENDS}}]
    return {**route, "on": True, "from": source, "to": which[0], "without": without}


def take_out(route, which):
    """The route without these earphones. What was chosen since then for other ears stays."""
    without = route.get("without", [])
    at = next((i for i, kept in enumerate(without) if kept["in"] == which), None)
    if at is None:
        return route
    was, later = without[at], without[at + 1:]
    after = later[0] if later else route
    if after["on"] and after["to"] == which[0]:
        after = {**after, **{key: was[key] for key in ENDS}}
    if later:
        return {**route, "without": [*without[:at], after, *later[1:]]}
    return {**after, "without": without[:at]}


def _scopes():
    return {what: audio.Scope() for what in ROUTES.values()}


def _heard_by(scope, sink):
    """The sink, with everything that goes into it also drawn."""
    def both(data):
        scope.add(data)
        sink(data)
    return both


async def _open(kind, *args):
    """Open a Player or Capture whose end can be awaited, without holding up the loop."""
    loop = asyncio.get_running_loop()
    gone = loop.create_future()

    def stopped():
        loop.call_soon_threadsafe(
            lambda: gone.done() or gone.set_exception(SoundError("The sound device was disconnected.")))
    opening = asyncio.ensure_future(asyncio.to_thread(kind, *args, stopped))
    try:
        return await asyncio.shield(opening), gone
    except asyncio.CancelledError:
        # Closed as soon as it has opened, or the speakers could stay muted.
        opening.add_done_callback(
            lambda t: t.exception() or loop.run_in_executor(None, t.result().close))
        raise


async def _first(*waits):
    """Wait for whichever ends first and pass on its result or error."""
    tasks = [asyncio.ensure_future(w) for w in waits]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        return done.pop().result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _hush(connection):
    """Returns once the other side has closed the connection."""
    while await connection.reader.read(1024):
        pass
    raise EOFError


async def _pump(connection, sink):
    while True:
        sink(await read(connection))


class _Run:
    def __init__(self, what, route, ears):
        self.what, self.route = what, route
        self.ears = ears  # names of the earphones it plays through
        self.id = None
        self.status, self.detail = "starting", None
        self.player = None  # when it plays here
        self.task = self.ends = self.failed = self.over = None


class HostSound:
    def __init__(self, host):
        self.host, self.config = host, host.config
        self.runs = {}
        self.scopes = _scopes()
        self._tasks = []
        self.microphones = {}  # computer id -> names
        self.outputs = {}  # computer id -> what audio.outputs() says there

    def start(self):
        here = self.config["id"]
        self._tasks = [
            asyncio.create_task(self._publish()),
            asyncio.create_task(watch_devices(
                lambda *found: self.heard_of(here, *found), self.host.engine.power, lambda: self.route("sound")["follow"]))]
        self.update()

    async def stop(self):
        tasks = [*self._tasks, *(run.task for run in self.runs.values())]
        self.runs = {}
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def heard_of(self, id_, names, outputs=None):
        """A computer has said which sound devices it has."""
        if isinstance(names, list):
            self.microphones[id_] = [str(name)[:200] for name in names[:50]]
        if isinstance(outputs, dict) and isinstance(outputs.get("others"), list):
            before, leaks, found = self.outputs.get(id_), bool(outputs.get("leaks")), outputs.get("earphones")
            if isinstance(found, list):  # not from before version 0.16
                found = [str(name)[:200] for name in found[:20]]
            self.outputs[id_] = {"leaks": leaks, "others": [str(name)[:200] for name in outputs["others"][:50]], "found": found}
            self._see_earphones(id_)
            run = self.runs.get("sound")
            if before and before["leaks"] != leaks and run and id_ in (run.route["from"], run.route["to"]):
                # Which device to play through or mute there has changed, so start again.
                del self.runs["sound"]
                run.task.cancel()
                self.update()

    # Following the earphones

    def _see_earphones(self, id_):
        """Those the system tells apart, and the one that was pointed out by hand while it is there."""
        there, own = self.outputs[id_], self.config["own_earphones"].get(id_)
        if there["found"] is None:
            there["earphones"] = None
            return
        there["earphones"] = there["found"] + [own] * (own in there["others"] and own not in there["found"])
        self._follow(id_, there["earphones"])
        self.update()  # it may play through others now

    def _ears(self, name, route):
        """What a route plays through when it follows the earphones: those in the computer where it is heard."""
        there = self.outputs.get(route["to"]) if name == "sound" and route["follow"] else None
        return (there or {}).get("earphones") or []

    def _set_own_earphones(self, which):
        """Point out the earphones of a computer whose system takes them for speakers. No computer: only the system's word counts."""
        known = {self.config["id"], *self.config["devices"]}
        id_, name = (which.get("id"), which.get("name")) if isinstance(which, dict) else (None, None)
        if id_ and (id_ not in known or not isinstance(name, str)):
            raise ProtocolError("malformed message")
        self.config["own_earphones"] = {**{key: value for key, value in self.config["own_earphones"].items() if key in known},
                                        id_: name[:200]} if id_ else {}
        for there in self.outputs:
            self._see_earphones(there)

    def _source(self, route, id_):
        """Whose sound is heard on a computer that got earphones: the other one, or the best of several."""
        others = [other for other in (route["from"], route["to"], self.config["id"], *self.config["devices"]) if other and other != id_]
        return next((other for other in others if other == self.config["id"] or other in self.host.links), others[0] if others else None)

    def _follow(self, id_, worn):
        """These earphones are in this computer now. What it had is remembered, so that it also
        counts when they were moved while Rybbon was closed."""
        before = self.config["earphones"].get(id_)
        if worn == before:
            return
        known = {self.config["id"], *self.config["devices"]}
        self.config["earphones"] = {**{key: value for key, value in self.config["earphones"].items() if key in known}, id_: worn}
        if before is None or not self.route("sound")["follow"]:
            return

        def moved(route):
            for name in before:
                if name not in worn:
                    route = take_out(route, [id_, name])
            for name in worn:
                if name not in before and (source := self._source(route, id_)):
                    route = put_in(route, [id_, name], source)
            return route
        self._set_everywhere(moved)

    def _set_everywhere(self, change):
        """Change the route, and the one that comes back when the scene that is on is turned off."""
        scene = self.config["scene"]
        if scene and "sound" in scene["before"]:
            self.config["scene"] = {**scene, "before": {**scene["before"], "sound": change(scene["before"]["sound"])}}
        self.config["sound"] = change(self.route("sound"))
        self.update()

    def _start_following(self, on):
        """Begin with the earphones that are in already, if it is clear which ones are meant."""
        def change(route):
            route = {**route, "without": []}
            worn = {id_: names for id_, names in self.config["earphones"].items()
                    if names and (id_ == self.config["id"] or id_ in self.host.links)}
            if not on or not worn:
                return route
            if route["on"] and route["to"] in worn:  # it is heard there because of them
                there, source, route = route["to"], route["from"], {**route, "on": False}
            elif len(worn) == 1:
                there = next(iter(worn))
                source = self._source(route, there)
            else:
                return route
            for name in worn[there] if source else ():
                route = put_in(route, [there, name], source)
            return route
        self._set_everywhere(change)

    async def set_output(self, id_, name):
        """Choose what a computer plays through."""
        name = str(name)[:200]
        if id_ == self.config["id"]:
            await asyncio.to_thread(audio.play_through, name)
            self.heard_of(id_, *await asyncio.to_thread(audio.devices))
        elif id_ in self.host.links:
            self.host.links[id_].connection.send("output", name=name)
        else:
            raise SoundError("That computer is not connected.")

    # Settings

    def route(self, name):
        """The saved route, with ends that exist."""
        here, others = self.config["id"], list(self.config["devices"])
        route = {"on": False, "volume": 1.0, "keep": False, "device": "", "follow": False, "without": [], **self.config[name]}
        first, second = route.get("from"), route.get("to")
        known = {here, *others}
        if not {first, second} <= known or first == second:
            other = others[0] if others else None
            first, second = (here, other) if name == "sound" else (other, here)
            route["on"], route["device"], route["without"] = False, "", []
        return {**route, "from": first, "to": second}

    def set_route(self, name, changes):
        if name not in ROUTES or not isinstance(changes, dict):
            raise ProtocolError("malformed message")
        if name == "sound" and "own" in changes:
            self._set_own_earphones(changes["own"])
            changes = {key: value for key, value in changes.items() if key != "own"}
        route = self.route(name)
        before, followed = (route["from"], route["to"]), route["follow"]
        known = {self.config["id"], *self.config["devices"]}
        for key, value in changes.items():
            if key in ("from", "to") and value in known:
                route[key] = value
            elif key in ("on", "keep") or key == "follow" and name == "sound":
                route[key] = bool(value)
            elif key == "device" and name == "mic" and isinstance(value, str):
                route[key] = value[:200]
            elif key == "volume":
                route[key] = min(1.0, max(0.0, float(value)))
            else:
                raise ProtocolError("malformed message")
        if route["from"] == route["to"]:  # choosing the other end trades places
            route["to" if "from" in changes else "from"] = before[0 if "from" in changes else 1]
        if route["from"] != before[0]:  # the choice was among the other computer's
            route["device"] = changes.get("device", "")
        self.config[name] = route
        if route["follow"] != followed:
            self._start_following(route["follow"])
        self.update()

    def view(self):
        """What the window shows, on every computer."""
        host = self.host
        view = {"computers": [
            {"id": self.config["id"], "name": self.config["name"], "look": self.config["look"],
             "os": host.backend.os_name, "online": True},
            *({"id": id_, "name": d["name"], "look": d["look"], "os": d["os"], "online": id_ in host.links}
              for id_, d in self.config["devices"].items())]}
        for computer in view["computers"]:
            computer["microphones"] = self.microphones.get(computer["id"], [])
            computer["outputs"] = self.outputs.get(computer["id"])
        view["own"] = self.config["own_earphones"]
        for name in ROUTES:
            route, run = self.route(name), self.runs.get(name)
            status = "off" if not route["on"] else run.status if run else "waiting"
            view[name] = {**route, "status": status, "detail": run.detail if run else None}
        return view

    async def _publish(self):
        """Keep the windows of the other computers up to date."""
        while True:
            view = self.view()
            text = json.dumps(view)
            for link in self.host.links.values():
                if link.sound != text:
                    link.sound = text
                    link.connection.send("sound", view=view)
            await asyncio.sleep(0.3)

    # Streams

    def update(self):
        """Start, stop and adjust streams to match the settings and who is connected."""
        for name, what in ROUTES.items():
            route, run = self.route(name), self.runs.get(name)
            ears = self._ears(name, route)
            here = self.config["id"]
            wanted = route["on"] and all(
                id_ == here or id_ in self.host.links for id_ in (route["from"], route["to"]))
            same = run and wanted and all(run.route[k] == route[k] for k in ("from", "to", "keep", "device")) and run.ears == ears
            if run and not same:
                del self.runs[name]
                run.task.cancel()
            if same:
                if run.route["volume"] != route["volume"]:
                    self._set_volume(run, route)
                run.route = route
            elif wanted:
                run = self.runs[name] = _Run(what, route, ears)
                run.task = asyncio.create_task(self._keep_going(run))

    def dropped(self, link):
        """A computer has gone. Its streams start afresh if it returns."""
        for name, run in list(self.runs.items()):
            if link.id in (run.route["from"], run.route["to"]):
                del self.runs[name]
                run.task.cancel()
        self.update()

    def _set_volume(self, run, route):
        if run.player:
            run.player.volume = route["volume"]
        elif route["to"] in self.host.links:
            self.host.links[route["to"]].connection.send("volume", id=run.id, value=route["volume"])

    async def _keep_going(self, run):
        while True:
            try:
                await self._stream(run)
            except SoundError as e:
                run.status, run.detail = e.code, str(e)
            except (OSError, EOFError, TimeoutError, ProtocolError):
                run.status, run.detail = "starting", None
            await asyncio.sleep(RETRY)

    async def _stream(self, run):
        loop = asyncio.get_running_loop()
        run.id = uuid.uuid4().hex
        run.ends = {"capture": loop.create_future(), "play": loop.create_future()}
        run.failed, run.over = loop.create_future(), asyncio.Event()
        opened = []
        try:
            if run.route["to"] == self.config["id"]:
                run.player, gone = await _open(audio.Player, run.what, run.route["volume"], run.ears)
                opened.append(run.player)
                sink, waits = run.player.push, [gone]
            else:
                far = await self._ask(run, "play", "to")
                sink, waits = lambda data: write(far, data), [_hush(far)]
            sink = _heard_by(self.scopes[run.what], sink)
            if run.route["from"] == self.config["id"]:
                capture, gone = await _open(
                    audio.Capture, run.what, run.route["keep"], run.route["device"],
                    lambda data: loop.call_soon_threadsafe(sink, data))
                opened.append(capture)
                waits.append(gone)
            else:
                near = await self._ask(run, "capture", "from")
                waits.append(_pump(near, sink))
            run.status, run.detail = "live", None
            await _first(run.failed, *waits)
        finally:
            run.over.set()
            run.player = None
            for device in opened:
                await asyncio.shield(asyncio.to_thread(device.close))

    async def _ask(self, run, do, end):
        """Have another computer open its end, and wait until it connects."""
        link = self.host.links[run.route[end]]
        link.connection.send("stream", id=run.id, do=do, what=run.what,
                             volume=run.route["volume"], keep=run.route["keep"], device=run.route["device"], ears=run.ears)
        async with asyncio.timeout(20):
            return await _first(asyncio.shield(run.ends[do]), asyncio.shield(run.failed))

    def failed(self, link, message):
        for run in self.runs.values():
            if run.id == message.get("id") and link.id in (run.route["from"], run.route["to"]):
                if run.failed and not run.failed.done():
                    code = "driver" if message.get("code") == "driver" else "error"
                    run.failed.set_exception(SoundError(str(message.get("detail"))[:300], code))

    async def serve(self, connection, id_):
        """A guest has connected its end of a stream."""
        request = await connection.expect("stream")
        end = {"capture": "from", "play": "to"}.get(request.get("do"))
        for run in self.runs.values():
            if end and run.id == request.get("id") and run.route[end] == id_:
                waiting = run.ends[request["do"]]
                if not waiting.done():
                    waiting.set_result(connection)
                    await run.over.wait()
                return
        raise ProtocolError("That stream has ended.")


class GuestSound:
    def __init__(self, guest):
        self.guest = guest
        self.scopes = _scopes()
        self.views = {}  # host id -> what it last said
        self._tasks = {}  # host id -> tasks
        self._players = {}  # stream id -> Player

    def view(self):
        return next(iter(self.views.values()), None)

    def set_route(self, name, changes):
        for id_ in self.views:
            self.guest.sessions[id_].send("route", name=name, changes=changes)
            return
        raise ProtocolError("Connect to your main computer first.")

    async def set_output(self, id_, name):
        for host in self.views:
            self.guest.sessions[host].send("output", id=id_, name=name)
            return
        raise SoundError("Connect to your main computer first.")

    async def _play_through(self, connection, name):
        try:
            await asyncio.to_thread(audio.play_through, str(name))
        except SoundError:
            pass  # the list sent next shows that nothing changed
        names, outputs = await asyncio.to_thread(audio.devices)
        connection.send("microphones", names=names, outputs=outputs)

    def opened(self, id_, connection):
        """A host has been reached."""
        task = asyncio.create_task(
            watch_devices(lambda names, outputs: connection.send("microphones", names=names, outputs=outputs), self.guest.engine.power,
                          lambda: any(view["sound"].get("follow") for view in self.views.values())))
        self._tasks.setdefault(id_, set()).add(task)

    def handle(self, id_, connection, m):
        if m["t"] == "sound":
            self.views[id_] = m["view"]
        elif m["t"] == "volume" and m["id"] in self._players:
            self._players[m["id"]].volume = m["value"]
        elif m["t"] in ("stream", "output"):
            task = asyncio.create_task(
                self._stream(id_, connection, m) if m["t"] == "stream" else self._play_through(connection, m["name"]))
            tasks = self._tasks.setdefault(id_, set())
            tasks.add(task)
            task.add_done_callback(tasks.discard)

    async def closed(self, id_):
        self.views.pop(id_, None)
        tasks = list(self._tasks.pop(id_, ()))
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _stream(self, id_, link, m):
        loop = asyncio.get_running_loop()
        connection = device = None
        try:
            if m["what"] not in ROUTES.values() or m["do"] not in ("play", "capture"):
                raise ProtocolError("malformed message")
            if m["do"] == "play":
                device, gone = await _open(audio.Player, m["what"], m["volume"], [str(name) for name in m.get("ears") or ()])
                self._players[m["id"]] = device
            connection = await self.guest.open_channel(id_, "sound")
            connection.send("stream", id=m["id"], do=m["do"])
            if m["do"] == "play":
                await _first(_pump(connection, _heard_by(self.scopes[m["what"]], device.push)), gone)
            else:
                sink = _heard_by(self.scopes[m["what"]], lambda data: write(connection, data))
                device, gone = await _open(
                    audio.Capture, m["what"], bool(m["keep"]), str(m.get("device") or ""),
                    lambda data: loop.call_soon_threadsafe(sink, data))
                await _first(_hush(connection), gone)
        except SoundError as e:
            link.send("stream_failed", id=m["id"], code=e.code, detail=str(e))
        except (OSError, EOFError, TimeoutError, ProtocolError, KeyError, TypeError, ValueError):
            pass  # the host starts again if the stream is still wanted
        finally:
            self._players.pop(m.get("id"), None)
            if device:
                await asyncio.shield(asyncio.to_thread(device.close))
            if connection:
                await connection.close()
