"""Shows the screen or camera of one computer on another, as pictures that follow what changes there.

The computer that looks says when it has seen a picture, and only then gets the next one. So
pictures never queue up, which would delay both them and the mouse. The cursor is sent by
itself, because it moves far more often than the rest changes.

A computer that can make video sends that, to a window that can play it. A few of its pictures
may be on their way at once, or it would be as slow as the way there and back.
"""

import asyncio
import io
import threading
import time
import urllib.parse
import uuid
from collections import deque

from . import protocol
from .protocol import ProtocolError
from .video import Packet, bitrate, codecs

EVERY = 1 / 20  # seconds between pictures, at least
CURSOR_EVERY = 1 / 60
AHEAD = 4  # pictures of a video on their way at once
QUEUE = .08  # seconds of a video on their way at once
LATE = .04  # seconds longer than the quickest, for a picture that had to queue
LEAST = 2_500_000  # bits a second of a video, however slow the way
FRESH = 15  # pictures at most since the one that stands by itself, for a window that starts in the middle
KEPT = 60  # pictures of a film, for a window that is a little late
LOW_EVERY = {"screen": 1 / 6, "camera": 1 / 15}  # between pictures while either computer saves energy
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
    """What this computer knows of a screen or camera it looks at."""

    def __init__(self, what, id_, width, video=()):
        self.what, self.id, self.width, self.video = what, id_, width, video
        self.status, self.detail = "starting", ""
        self.number, self.picture, self.cursor = 0, None, None
        self.asked = time.monotonic()
        self.news = threading.Condition()  # what a window waits for
        self.connection = self.task = None
        self.count, self.packets = 0, deque(maxlen=KEPT)  # (number, packet of video or JPEG, more about it)

    def tell(self, **changes):
        with self.news:
            for key, value in changes.items():
                setattr(self, key, value)
            self.news.notify_all()


class Screens:
    def __init__(self, engine):
        self.engine = engine
        self.watches = {}  # ("screen" or "camera", computer id) -> Watch
        self.watched_by = {}  # connection -> name of the computer that looks at this one
        self._showing = set()  # tasks
        self._summoned = {}  # number -> future with the connection
        self._next = float(int(time.time())) * 1000  # so that a new window never takes an old picture for its own

    # Looking

    def look(self, id_, after, cursor, status, width, what="screen"):
        """What is new since a window last asked, waiting a little for it. For the threads of the window's server."""
        watch = self.watches.get((what, id_))
        if not watch or watch.task.done():
            watch = asyncio.run_coroutine_threadsafe(self._begin(what, id_, width), self.engine.loop).result(5)
        watch.asked = time.monotonic()
        if watch.width != width:
            self.engine.loop.call_soon_threadsafe(self._resize, watch, width)
        point = lambda: "" if watch.cursor is None else "{},{}".format(*watch.cursor)
        with watch.news:
            watch.news.wait_for(lambda: watch.number > after or point() != cursor or watch.status != status, 1)
            return {"X-Status": watch.status, "X-Detail": urllib.parse.quote(watch.detail), "X-Number": str(watch.number),
                    "X-Cursor": point()}, watch.picture if watch.number > after else b""

    def film(self, id_, width, video, send, what="film"):
        """Hand send() all there is to see and to know, as it comes, until it raises. For the threads of the window's server."""
        video = codecs(video)
        watch = told = None
        while True:
            now_on = self.watches.get((what, id_))
            if not now_on or now_on.task.done():
                now_on = asyncio.run_coroutine_threadsafe(self._begin(what, id_, width, video), self.engine.loop).result(5)
            if now_on is not watch:
                watch, last, lost, asked = now_on, 0, True, False  # lost: until a picture comes that stands by itself
            if (watch.width, watch.video) != (width, video):
                self.engine.loop.call_soon_threadsafe(self._resize, watch, width, video)
            watch.asked = time.monotonic()
            now = lambda: {"status": watch.status, "detail": watch.detail, "cursor": watch.cursor}
            with watch.news:
                watch.news.wait_for(lambda: watch.count > last or now() != told, 1)
                told, new = now(), [p for p in watch.packets if p[0] > last]
            if new:
                lost = lost or new[0][0] != last + 1  # too late for some
                last = new[-1][0]
            if lost and new:
                alone = [i for i, (_, _, about) in enumerate(new) if about.get("key", True)]
                if alone and len(new) - alone[-1] <= FRESH:
                    new, lost, asked = new[alone[-1]:], False, False
                else:
                    new = []
                    if not asked:
                        asked = True
                        self.engine.loop.call_soon_threadsafe(self._ask_key, watch)
            for _, data, about in new:
                send({**told, **about}, data)
                watch.asked = time.monotonic()
            if not new:
                send(told, b"")

    def _ask_key(self, watch):
        if watch.connection:
            watch.connection.send("key")

    async def _begin(self, what, id_, width, video=()):
        watch = self.watches.get((what, id_))
        if not watch or watch.task.done():
            watch = self.watches[what, id_] = Watch(what, id_, width, video)
            watch.task = asyncio.create_task(self._keep_looking(watch))
        return watch

    def _resize(self, watch, width, video=()):
        watch.width, watch.video = width, video
        if watch.connection:
            watch.connection.send("width", width=width, video=video)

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
            if self.watches.get((watch.what, watch.id)) is watch:
                del self.watches[watch.what, watch.id]

    async def _look(self, watch):
        connection = watch.connection = await self.engine.role.reach_screen(watch.id, watch.width, watch.what, watch.video)
        pinger = asyncio.create_task(protocol.keep_alive(connection))
        try:
            while True:
                m = await connection.receive()
                if m["t"] in ("picture", "video"):
                    size = m.get("size")
                    if not isinstance(size, int) or not 0 < size <= protocol.MAX_MESSAGE:
                        raise ProtocolError("malformed message")
                    async with asyncio.timeout(protocol.DEAD_AFTER * 2):
                        picture = await connection.reader.readexactly(size)
                    self._got(watch, picture, _about(m) if m["t"] == "video" else {"trip": m.get("trip")})
                    if self.engine.power.low:  # the next one comes only after this
                        pause = LOW_EVERY["camera" if watch.what == "camera" else "screen"] * (AHEAD if m["t"] == "video" else 1)
                        self.engine.loop.call_later(pause, lambda: watch.connection is connection and connection.send("seen"))
                    else:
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

    def _got(self, watch, picture, about={}):
        self._next += 1
        watch.count += 1
        about = {"codec": "jpeg", **about}
        if about["codec"] == "jpeg":
            watch.packets.clear()  # each stands by itself, so nobody needs the ones before
        watch.packets.append((watch.count, picture, about))
        watch.tell(number=self._next, picture=picture, status="live", detail="")

    def in_use(self):
        return bool(self.watches or self._showing)

    def hide(self):
        """Stop showing this screen to anyone."""
        for connection in list(self.watched_by):
            connection.writer.close()

    # Between computers

    async def summon(self, link, width, what, video=()):
        """Have another computer connect and show its screen or camera."""
        number, arrived = uuid.uuid4().hex, asyncio.get_running_loop().create_future()
        self._summoned[number] = arrived, link.id
        link.connection.send("show", id=number, width=width, what=what, video=video)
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
            host, of, what = self.engine.role, request.get("of"), request.get("what")
            name = host.config["devices"][id_]["name"]
            if of == host.config["id"]:
                await self.show(connection, request.get("width"), name, what, request.get("video"), id_)
            elif of in host.links and of != id_ and what != "display":  # which only this computer may ask for
                far = await self.summon(host.links[of], request.get("width"), what, codecs(request.get("video")))
                try:
                    await _join(connection, far)
                finally:
                    await far.close()
            else:
                raise ProtocolError("That computer is not connected.")
        else:
            raise ProtocolError("malformed message")

    async def show(self, connection, width, name, what="screen", video=(), id_=None):
        """Show this computer's screen or camera until the other side goes."""
        second = getattr(self.engine.role, "second", None) if what == "display" else None  # the screen that is there for it
        if what != "camera" and not second:
            self.watched_by[connection] = name
        self._showing.add(asyncio.current_task())
        tasks, opened = [], False
        view = {"width": _width(width), "video": codecs(video), "camera": None}
        try:
            if second:
                await second.open(connection, id_, _width(width))
                opened = True
            elif what != "camera" and not self.engine.config["share_screen"]:
                raise ScreenError(f"{self.engine.config['name']} does not let other computers see its screen. Turn that on in Settings there.")
            ready = _Way()
            tasks = [asyncio.create_task(t) for t in (
                self._listen(connection, view, ready), protocol.keep_alive(connection),
                *([self._film_camera(lambda picture: _send(connection, picture, ready), ready)] if what == "camera"
                  else [self._point(connection, view), self._film(connection, view, ready, second)]))]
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
            if opened:
                second.closed(connection)

    async def _listen(self, connection, view, ready):
        while True:
            m = await connection.receive()
            if m["t"] == "seen":
                ready.seen()
            elif m["t"] == "width":
                view.update(width=_width(m.get("width")), video=codecs(m.get("video")))
            elif m["t"] == "key" and view["camera"]:
                view["camera"].key = True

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

    async def _film(self, connection, view, ready, second=None):
        """Send a picture whenever something has changed and the one before has been seen. second: only of that screen."""
        backend, asked, taken, film = self.engine.backend, None, 0.0, False
        while True:
            await ready.wait()
            pause = LOW_EVERY["screen"] if self.engine.power.low else 0 if film else EVERY  # a film keeps its own time
            if (wait := taken + pause - time.monotonic()) > 0:
                await asyncio.sleep(wait)
            camera = view["camera"]
            at = (await second.place(connection))[:2] if second else self._cursor()
            wanted = view["width"], view["video"]
            moved = second.area != camera.area if second and camera else (
                camera and at and not _within(at, camera.area) and _within(at, backend.screen()))
            if not camera or wanted != asked or moved:
                # First, at another size, or on the monitor that the cursor has gone to.
                view["camera"] = None
                if camera:
                    await asyncio.shield(asyncio.to_thread(camera.close))
                asked = wanted
                camera = view["camera"] = await _open(backend.camera, wanted[0], at, wanted[1])
            camera.bits = ready.bits
            if picture := await _take(camera):
                taken, film = time.monotonic(), isinstance(picture, list)
                for packet in picture if film else [picture]:
                    _send(connection, packet, ready)

    async def _film_camera(self, send, ready):
        """Send what this computer's camera sees for as long as it is lent. Each time once the last has been seen."""
        camera = name = None
        try:
            for _ in range(10):  # that it was turned on may take a moment to get here
                view = self.engine.webcam.view()
                if view and view["on"]:
                    break
                await asyncio.sleep(.15)
            while True:
                await ready.wait()
                chosen = self.engine.webcam.lent()["device"]
                if not camera or chosen != name:
                    if camera:
                        closing, camera = camera, None
                        await asyncio.shield(asyncio.to_thread(closing.close))
                    camera, name = await _open(self.engine.backend.webcam, chosen), chosen
                if picture := await _take(camera):
                    send(picture)
                    if self.engine.power.low:
                        await asyncio.sleep(LOW_EVERY["camera"])
        finally:
            if camera:
                await asyncio.shield(asyncio.to_thread(camera.close))


async def _open(kind, *args):
    """Open something that takes pictures, and close it again if nobody waits for it any more."""
    opening = asyncio.ensure_future(asyncio.to_thread(kind, *args))
    try:
        return await asyncio.shield(opening)
    except asyncio.CancelledError:
        opening.add_done_callback(lambda t: t.exception() or t.result().close())
        raise


async def _take(camera):
    taking = asyncio.ensure_future(asyncio.to_thread(camera.take, .5))
    try:
        return await asyncio.shield(taking)
    except asyncio.CancelledError:
        await asyncio.wait([taking])  # it must not be closed in the middle of this
        raise


class _Way:
    """The pictures between here and there. The next one leaves when there is room for it.

    When everything on a screen changes at once, a video can be more than Wi-Fi carries. Its pictures
    then queue up, and each comes late. So this measures what gets through, and says how many bits
    a second the video may have: less as soon as pictures queue up, and more again once they do not.
    """

    def __init__(self, clock=time.monotonic):
        self.sent, self.most, self.trip = deque(), 1, None
        self.bits = self._full = None  # a second, once it is video
        self._clock, self._flying, self._arrived = clock, 0, 0  # bytes
        self._quick = [None, None]  # the shortest trips of these seconds and of those before
        self._since = self._changed = clock()
        self._before = 0  # what had arrived when the bits last changed
        self._room = asyncio.Event()
        self._room.set()

    async def wait(self):
        await self._room.wait()

    def add(self, most, size=0, full=None):
        """A picture of this size has left. full: the bits a second that such a video has at best."""
        if full != self._full:
            self.bits = self._full = full
        self.sent.append((self._clock(), size, self._arrived))
        self._flying += size
        self.most = most
        self._look()

    def seen(self):
        if self.sent:
            at, size, arrived = self.sent.popleft()
            trip = self._clock() - at
            self.trip = round(trip * 1000, 1)  # milliseconds there and back
            self._flying -= size
            self._arrived += size
            if self.bits:
                self._learn(trip, self._arrived - arrived)
        self._look()

    def _look(self):
        full = self.bits and self._flying > self.bits / 8 * QUEUE
        if not self.sent or len(self.sent) < self.most and not full:
            self._room.set()
        else:
            self._room.clear()

    def _learn(self, trip, size):
        """size: the bytes that arrived during this trip."""
        now = self._clock()
        if now - self._since > 5:
            self._quick, self._since = [None, self._quick[0]], now
        self._quick[0] = min(trip, self._quick[0] or trip)
        late, passed = trip - min(q for q in self._quick if q), now - self._changed
        if late > LATE and size > self.bits / 8 * LATE and passed > max(.15, trip):
            through = size * 8 / trip
            self._change(max(LEAST, self.bits / 2, min(self.bits, through) * .8))
        elif passed > .25:
            # More only where this much has been of use, as a still screen proves nothing.
            if late < LATE / 2 and self.bits < self._full and (self._arrived - self._before) * 8 / passed > self.bits / 2:
                self._change(min(self._full, self.bits * 1.1))
            elif passed > .5:
                self._change(self.bits)

    def _change(self, bits):
        self.bits, self._changed, self._before = min(self._full, int(bits)), self._clock(), self._arrived


def _send(connection, picture, ready):
    video = isinstance(picture, Packet)
    data = picture.data if video else picture
    connection.send("video" if video else "picture", size=len(data), trip=ready.trip, **(picture.about() if video else {}))
    connection.writer.write(data)
    ready.add(AHEAD if video else 1, len(data), bitrate(picture.width, picture.height) if video else None)


def _about(m):
    """What is known of a picture of a video. It goes to the window, so only what it should have."""
    if m.get("codec") not in codecs((m.get("codec"),)) or not all(isinstance(m.get(k), int) and 0 < m[k] <= 8192 for k in ("width", "height")):
        raise ProtocolError("malformed message")
    number = lambda v: float(v) if isinstance(v, (int, float)) else None
    return {"codec": m["codec"], "key": bool(m.get("key")), "width": m["width"], "height": m["height"],
            "took": number(m.get("took")), "trip": number(m.get("trip")), "how": str(m.get("how", ""))[:100]}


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
