"""Shows the screen of one computer on another, as pictures that follow what changes there.

The computer that looks says when it has seen a picture, and only then gets the next one. So
pictures never queue up, which would delay both them and the mouse. The cursor is sent by
itself, because it moves far more often than the rest changes.
"""

import asyncio
import io
import threading
import time
import urllib.parse
import uuid

from . import protocol
from .protocol import ProtocolError

EVERY = 1 / 20  # seconds between pictures, at least
CURSOR_EVERY = 1 / 30
GONE_AFTER = 4  # seconds without a window that asks before we stop looking
RETRY = 3
WIDTHS = (640, 3840)
QUALITY = 72


class ScreenError(Exception):
    pass


def shrink(image, width):
    """A picture no wider than this as JPEG. image: from PIL, with any four or three channels in BGR order."""
    from PIL import Image
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.BILINEAR, reducing_gap=1.1)
    if image.mode == "RGBX":  # holding BGRX
        image = Image.frombuffer("RGB", image.size, image.tobytes(), "raw", "BGRX")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=QUALITY)
    return out.getvalue()


class Watch:
    """What this computer knows of a screen it looks at."""

    def __init__(self, id_, width):
        self.id, self.width = id_, width
        self.status, self.detail = "starting", ""
        self.number, self.picture, self.cursor = 0, None, None
        self.asked = time.monotonic()
        self.news = threading.Condition()  # what a window waits for
        self.connection = self.task = None

    def tell(self, **changes):
        with self.news:
            for key, value in changes.items():
                setattr(self, key, value)
            self.news.notify_all()


class Screens:
    def __init__(self, engine):
        self.engine = engine
        self.watches = {}  # computer id -> Watch
        self.watched_by = {}  # connection -> name of the computer that looks at this one
        self._showing = set()  # tasks
        self._summoned = {}  # number -> future with the connection
        self._next = float(int(time.time())) * 1000  # so that a new window never takes an old picture for its own

    # Looking

    def look(self, id_, after, cursor, status, width):
        """What is new since a window last asked, waiting a little for it. For the threads of the window's server."""
        watch = self.watches.get(id_)
        if not watch or watch.task.done():
            watch = asyncio.run_coroutine_threadsafe(self._begin(id_, width), self.engine.loop).result(5)
        watch.asked = time.monotonic()
        if watch.width != width:
            self.engine.loop.call_soon_threadsafe(self._resize, watch, width)
        point = lambda: "" if watch.cursor is None else "{},{}".format(*watch.cursor)
        with watch.news:
            watch.news.wait_for(lambda: watch.number > after or point() != cursor or watch.status != status, 1)
            return {"X-Status": watch.status, "X-Detail": urllib.parse.quote(watch.detail), "X-Number": str(watch.number),
                    "X-Cursor": point()}, watch.picture if watch.number > after else b""

    async def _begin(self, id_, width):
        watch = self.watches.get(id_)
        if not watch or watch.task.done():
            watch = self.watches[id_] = Watch(id_, width)
            watch.task = asyncio.create_task(self._keep_looking(watch))
        return watch

    def _resize(self, watch, width):
        watch.width = width
        if watch.connection:
            watch.connection.send("width", width=width)

    async def stop(self):
        tasks = [*(watch.task for watch in self.watches.values()), *self._showing]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.watches.clear()

    async def _keep_looking(self, watch):
        """Until no window has asked for a while."""
        async def abandoned():
            while time.monotonic() - watch.asked < GONE_AFTER:
                await asyncio.sleep(.5)

        async def looking():
            while True:
                try:
                    await self._look(watch)
                except ScreenError as e:
                    watch.tell(status="failed", detail=str(e), cursor=None)
                except (OSError, EOFError, TimeoutError, ProtocolError, KeyError):
                    watch.tell(status="starting", detail="", cursor=None)
                await asyncio.sleep(RETRY if watch.status == "failed" else .7)

        tasks = [asyncio.create_task(abandoned()), asyncio.create_task(looking())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self.watches.get(watch.id) is watch:
                del self.watches[watch.id]

    async def _look(self, watch):
        connection = watch.connection = await self.engine.role.reach_screen(watch.id, watch.width)
        pinger = asyncio.create_task(protocol.keep_alive(connection))
        try:
            while True:
                m = await connection.receive()
                if m["t"] == "picture":
                    size = m.get("size")
                    if not isinstance(size, int) or not 0 < size <= protocol.MAX_MESSAGE:
                        raise ProtocolError("malformed message")
                    async with asyncio.timeout(protocol.DEAD_AFTER * 2):
                        picture = await connection.reader.readexactly(size)
                    self._next += 1
                    watch.tell(number=self._next, picture=picture, status="live", detail="")
                    connection.send("seen")
                elif m["t"] == "cursor":
                    at = m.get("at")
                    good = isinstance(at, list) and len(at) == 2 and all(isinstance(v, (int, float)) for v in at)
                    watch.tell(cursor=[round(float(v), 4) for v in at] if good else None)
                elif m["t"] == "failed":
                    raise ScreenError(str(m.get("detail"))[:300])
                elif m["t"] == "error":
                    raise ScreenError(str(m.get("message"))[:300])
        finally:
            watch.connection = None
            pinger.cancel()
            await connection.close()

    def hide(self):
        """Stop showing this screen to anyone."""
        for connection in list(self.watched_by):
            connection.writer.close()

    # Between computers

    async def summon(self, link, width):
        """Have another computer connect and show its screen."""
        number, arrived = uuid.uuid4().hex, asyncio.get_running_loop().create_future()
        self._summoned[number] = arrived, link.id
        link.connection.send("show", id=number, width=width)
        try:
            async with asyncio.timeout(10):
                return await arrived
        finally:
            del self._summoned[number]

    async def serve(self, connection, id_):
        """Another computer has connected, to show its screen or to look at one."""
        request = await connection.receive(10)
        if request["t"] == "showing":
            arrived, expected = self._summoned.get(request.get("id")) or (None, None)
            if not arrived or arrived.done() or expected != id_:
                raise ProtocolError("That screen is no longer wanted.")
            arrived.set_result(connection)
            await connection.writer.wait_closed()  # whoever wanted it closes it
        elif request["t"] == "watch":
            host, of = self.engine.role, request.get("of")
            name = host.config["devices"][id_]["name"]
            if of == host.config["id"]:
                await self.show(connection, request.get("width"), name)
            elif of in host.links and of != id_:
                far = await self.summon(host.links[of], request.get("width"))
                try:
                    await _join(connection, far)
                finally:
                    await far.close()
            else:
                raise ProtocolError("That computer is not connected.")
        else:
            raise ProtocolError("malformed message")

    async def show(self, connection, width, name):
        """Show this computer's screen until the other side goes."""
        self.watched_by[connection] = name
        self._showing.add(asyncio.current_task())
        tasks = []
        view = {"width": _width(width), "camera": None}
        try:
            if not self.engine.config["share_screen"]:
                raise ScreenError(f"{self.engine.config['name']} does not let other computers see its screen. Turn that on in Settings there.")
            ready = asyncio.Event()
            ready.set()
            tasks = [asyncio.create_task(t) for t in (
                self._listen(connection, view, ready), protocol.keep_alive(connection),
                self._point(connection, view), self._film(connection, view, ready))]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            done.pop().result()
        except ScreenError as e:
            connection.send("failed", detail=str(e))
            await asyncio.sleep(.2)  # for it to arrive
        finally:
            self.watched_by.pop(connection, None)
            self._showing.discard(asyncio.current_task())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if view["camera"]:
                await asyncio.shield(asyncio.to_thread(view["camera"].close))

    async def _listen(self, connection, view, ready):
        while True:
            m = await connection.receive()
            if m["t"] == "seen":
                ready.set()
            elif m["t"] == "width":
                view["width"] = _width(m.get("width"))

    def _cursor(self):
        """Where the cursor is on this computer, or None while it is on another one."""
        return None if getattr(self.engine.role, "active", None) else self.engine.backend.cursor()

    async def _point(self, connection, view):
        """Say where the cursor is, as a share of the picture's width and height."""
        last = "nothing yet"
        while True:
            at, camera = self._cursor(), view["camera"]
            if at and camera:
                left, top, width, height = camera.area
                at = [round((at[0] - left) / width, 4), round((at[1] - top) / height, 4)]
                if not (0 <= at[0] <= 1 and 0 <= at[1] <= 1):
                    at = None
            else:
                at = None
            if at != last:
                last = at
                connection.send("cursor", at=at)
            await asyncio.sleep(CURSOR_EVERY)

    async def _film(self, connection, view, ready):
        """Send a picture whenever something has changed and the one before has been seen."""
        backend, width, taken = self.engine.backend, None, 0.0
        while True:
            await ready.wait()
            await asyncio.sleep(max(0, taken + EVERY - time.monotonic()))
            camera, at = view["camera"], self._cursor()
            if not camera or width != view["width"] or at and not _within(at, camera.area) and _within(at, backend.screen()):
                # First, at another size, or on the monitor that the cursor has gone to.
                view["camera"] = None
                if camera:
                    await asyncio.shield(asyncio.to_thread(camera.close))
                width = view["width"]
                opening = asyncio.ensure_future(asyncio.to_thread(backend.camera, width, at))
                try:
                    camera = view["camera"] = await asyncio.shield(opening)
                except asyncio.CancelledError:
                    opening.add_done_callback(lambda t: t.exception() or t.result().close())
                    raise
            taking = asyncio.ensure_future(asyncio.to_thread(camera.take, .5))
            try:
                picture = await asyncio.shield(taking)
            except asyncio.CancelledError:
                await asyncio.wait([taking])  # it must not be closed in the middle of this
                raise
            if picture:
                taken = time.monotonic()
                ready.clear()
                connection.send("picture", size=len(picture))
                connection.writer.write(picture)


def _within(at, area):
    left, top, width, height = area
    return left <= at[0] < left + width and top <= at[1] < top + height


def _width(value):
    return min(WIDTHS[1], max(WIDTHS[0], value)) if isinstance(value, int) else 1280


async def _join(one, other):
    """Pass everything on between two connections until either ends."""
    async def pump(source, target):
        while data := await source.reader.read(1 << 16):
            target.writer.write(data)
            await target.writer.drain()

    tasks = [asyncio.create_task(pump(one, other)), asyncio.create_task(pump(other, one))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
