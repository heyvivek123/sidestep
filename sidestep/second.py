"""One computer as one more screen of another.

The system of the one gets a screen that is not there, on the side of the desk where the other computer is. That computer
opens a window over its whole screen and asks to see it, the same way as it would look at any other screen. The extra
screen is only part of the desktop while somebody sees it, as windows would get lost there.

The host runs this, whichever way round it is: a guest can be a screen of the host, and the host one of a guest.
"""

import asyncio
import time

from .screens import ScreenError

SINCE = (0, 18)  # the first version that can be a screen
ANSWER = 15  # seconds for the other computer to open its window
GRACE = 6  # seconds to come back after it went away
LOOK_EVERY = 1  # seconds between looks at where the extra screen is
WIDEST = 2560  # pixels, as more would only slow it down


def all_screens(backend):
    """Each monitor of this computer as (left, top, width, height), the main one first."""
    return getattr(backend, "screens", lambda: None)() or [backend.screen()]


def main_screen(backend):
    return all_screens(backend)[0]


class ExtraScreen:
    """The screen that this computer has while another one shows it."""

    def __init__(self, role):
        self.role, self.engine = role, role.engine
        self.extra = getattr(role.backend, "extra_screen", lambda: None)()  # what makes one, where the system can
        self.area = None
        self._looked = 0.0
        self._viewers = set()  # the connections that show it
        self._lock = asyncio.Lock()
        self._giving_up = None
        self._let_sleep()  # had the last run no time for it

    def _let_sleep(self):
        """Where a closed lid does not matter while the extra screen is there, it matters again."""
        getattr(self.extra, "let_sleep", lambda: None)()

    def _wanted(self, id_, width):
        """How that computer is to have it: its size, the side of the desktop, and how large things are, or None to
        leave that. Nothing at all if it is not to have it."""

    def _changed(self, on):
        """It is part of the desktop now, or no longer."""

    def end(self, why=None):
        """Take it away. why: what went wrong, if something did."""

    def _give_up_in(self, seconds, why=None):
        self._keep()
        self._giving_up = self.engine.loop.call_later(seconds, self.end, why)

    def _keep(self):
        if self._giving_up:
            self._giving_up.cancel()
            self._giving_up = None

    def _send_away(self):
        for connection in self._viewers:
            connection.writer.close()  # or it would get in the way of the next one
        self._viewers.clear()

    async def _off(self):
        async with self._lock:
            if self._viewers:
                return  # wanted again
            self.area = None
            try:
                await asyncio.to_thread(self.extra.turn_off)
            except (ScreenError, OSError) as e:
                print(f"Second screen: {e}")
            self._changed(False)

    # For the connection that shows it

    async def open(self, connection, id_, width):
        """Make it part of the desktop, as sharp as that computer asks for."""
        async with self._lock:
            wanted = self._wanted(id_, width)
            if not wanted:
                raise ScreenError("This is no longer a screen of the other computer.")
            self._keep()
            try:
                if not self.area:
                    self.area = await asyncio.to_thread(self.extra.turn_on, *wanted)
                self._looked = time.monotonic()
                self._viewers.add(connection)
                self._changed(True)
            except (ScreenError, OSError) as e:
                self.end(str(e))
                raise ScreenError(str(e)) from None
            finally:
                if not self._viewers and self._wanted(id_, width):  # it went away in the meantime
                    self._give_up_in(GRACE)

    def closed(self, connection):
        if connection in self._viewers:
            self._viewers.discard(connection)
            if not self._viewers:
                self._give_up_in(GRACE)

    async def place(self, connection):
        """Where it is on the desktop. The person can move it, or give it another size, in the settings of the system."""
        if connection in self._viewers and time.monotonic() - self._looked > LOOK_EVERY:
            self._looked = time.monotonic()
            area = await asyncio.to_thread(self.extra.area)
            if connection in self._viewers:
                if not area:
                    self.end()
                elif area != self.area:
                    self.area = area
                    self._changed(True)
        if connection not in self._viewers or not self.area:
            raise ScreenError("The extra screen was turned off.")
        return self.area


class LentScreen(ExtraScreen):
    """The extra screen of a guest, which the host shows. The host says when."""

    def __init__(self, guest):
        super().__init__(guest)
        self.id = None  # of the host that is to show it
        self._size, self._side = None, "left"

    def able(self):
        return bool(self.extra and self.extra.installed())

    def turn(self, id_, m):
        """What the host has said: to be ready to show it, or no longer."""
        if not m["on"]:
            if self.id == id_:
                self.end()
            return
        size = int(m["w"]), int(m["h"])
        if not self.able() or not all(200 <= v <= 10_000 for v in size) or m["side"] not in ("left", "right", "up", "down"):
            return
        if self.id != id_:
            self.end()
        self._keep()
        self.id, self._size, self._side = id_, size, m["side"]
        if not self._viewers:
            self._give_up_in(ANSWER + GRACE)

    def _wanted(self, id_, width):
        if self.id == id_:
            return self._size, self._side, None

    def _changed(self, on):
        self.role.screen_changed(on)

    def end(self, why=None):
        self._keep()
        self._send_away()
        if self.id:
            self.id = None
            self.engine.spawn(self._off())

    async def stop(self):
        self._keep()
        self._send_away()
        self.id = None
        if self.extra:
            await self._off()
            self._let_sleep()


class SecondScreen(ExtraScreen):
    """What the host knows of which computer is a screen of which."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.id = None  # of the computer that is a screen, or is about to be
        self.of = None  # the guest that it is a screen of, if it is this computer. Otherwise it is one of this computer
        self.status = "off"  # or "installing", "opening", "on"
        self._turns = 0  # how often it was turned on or off, to tell what is no longer wanted
        self._side = "right"  # of the desktop
        self._lost = False  # whether the cursor had to leave the guest that this is a screen of

    def view(self):
        return {"able": bool(self.extra), "id": self.id, "status": self.status, "of": self.of, "lenders": self._lenders()}

    def _lenders(self):
        """The guests that this computer can be a screen of."""
        return [link.id for link in self.host.links.values() if link.able]

    def covers(self):
        """Whether the screen of this computer is one of a guest, so that there is nothing of its own to see."""
        return bool(self.of)

    async def start(self):
        """Windows remembers its screens. If the last run ended before it could, take this one away."""
        if self.extra:
            await self._off()

    def turn(self, link):
        """Have a guest be a screen of this computer."""
        if self.id != link.id:
            self._begin(link.id, None)
            self.engine.spawn(self._start(link))

    def turn_around(self, link):
        """Be a screen of a guest."""
        if self.of == link.id:
            return
        self._begin(self.host.config["id"], link.id)
        link.extra, old = None, self._watch(link.id)
        if old:
            old.task.cancel()  # what the last window knew, so that the new one asks anew
        self._tell(True)
        self.engine.on_extend(link.id, True)
        self.host.keep_awake()
        self.engine.spawn(self._follow(self._turns, old))

    def _begin(self, id_, of):
        self.end()
        self.id, self.of, self.status, self.host.notice = id_, of, "opening", None
        self._lost = False

    def cursor_lost(self):
        """The connection dropped or this computer was locked. There is nothing for the cursor on a screen that is
        covered, so it goes back to the guest as soon as it can."""
        self._lost = self.covers()

    async def _start(self, link):
        turn = self._turns
        try:
            there = await asyncio.to_thread(self.extra.installed)
            if turn != self._turns:
                return  # no longer wanted
            if not there:
                self.status = "installing"
                there = await asyncio.to_thread(self.extra.ask, "install")
                if turn != self._turns:
                    return
                if not there:
                    raise ScreenError("The extra screen was not installed, so nothing has changed.")
                self.status = "opening"
            if self.host.active:
                self.host.do_switch(None)
            self._side = self.host._towards(link)
            self._tell(True)
            self._give_up_in(ANSWER, f"{link.options['name']} did not open its window.")
        except (ScreenError, OSError) as e:
            if turn == self._turns:
                self.end(str(e))

    def _watch(self, id_):
        """What the window here knows of the extra screen of that guest."""
        return self.engine.screens.watches.get(("display", id_))

    async def _follow(self, turn, old):
        """Look after being a screen of a guest, until it ends."""
        fine, why = time.monotonic(), None  # when all was well, and what is wrong since
        while turn == self._turns:
            link, watch = self.host.links.get(self.of), self._watch(self.of)
            if watch is old:
                watch = None
            if watch and watch.status == "failed":
                why = watch.detail
            if link and link.extra and watch and watch.status == "live":
                fine, why = time.monotonic(), None
                if self.status == "opening" or self._lost and self.host.backend.cursor() and not self.host.backend.locked():
                    self.status, self._lost = "on", False
                    if not self.host.active:
                        self.host.go_to_extra(link)
            elif self.status == "opening" and why:
                self.end(why)
            elif time.monotonic() - fine > (GRACE if self.status == "on" else ANSWER):
                self.end(why or "The extra screen did not come, so nothing has changed.")
            await asyncio.sleep(.1)

    def _tell(self, on):
        """Have the other computer do its part."""
        link = self.host.links.get(self.of or self.id)
        if not link:
            return
        if not self.of:
            link.connection.send("extend", on=on)
        elif on:
            width, height = main_screen(self.host.backend)[2:]
            less = min(1, WIDEST / width)
            link.connection.send("lend", on=True, w=round(width * less), h=round(height * less), side=self.host.side_of(link))
        else:
            link.connection.send("lend", on=False)

    def joined(self, link):
        """A computer has connected. Its window may still be open from before."""
        if link.id in (self.id, self.of) and self.status != "installing":
            self._tell(True)
        elif self.extra and link.speaks(SINCE):
            link.connection.send("extend", on=False)

    def end(self, why=None):
        of, was = self.of, self._finish(why)
        if was and not of:
            self.engine.spawn(self._off())

    def _finish(self, why=None):
        """All of ending it but the desktop, which takes a moment. Gives which computer was a screen."""
        self._keep()
        id_, of = self.id, self.of
        if not id_:
            return None
        self._tell(False)
        self.id, self.of, self.status = None, None, "off"
        self._turns += 1
        if why:
            self.host.notice = why
        if of:
            if watch := self._watch(of):
                watch.task.cancel()
            self.engine.on_extend(of, False)
            self.host.keep_awake()
        else:
            self._send_away()
        return id_

    async def stop(self):
        self._finish()
        if self.extra:
            await self._off()
            self._let_sleep()

    def _wanted(self, id_, width):
        link = self.host.links.get(id_)
        if link and self.id == id_ and self.status != "installing":
            shape = link.parts[0]
            fresh = not self.host.config["screen_scaled"]  # later on it is up to the person
            return (width, round(width * shape[3] / shape[2])), self._side, width / shape[2] if fresh else None

    def _changed(self, on):
        self.host._measured = 0.0  # the desktop has another size
        if on:
            self.status = "on"
            if not self.host.config["screen_scaled"]:
                self.host.config["screen_scaled"] = True
