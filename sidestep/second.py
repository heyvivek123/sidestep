"""Another computer as one more screen of this one.

The system gets a screen that is not there, on the side of the desk where that computer is. That computer opens a window
over its whole screen and asks to see it, the same way as it would look at any other screen. The extra screen
is only part of the desktop while somebody sees it, as windows would get lost there.
"""

import asyncio
import time

from .screens import ScreenError

SINCE = (0, 18)  # the first version that can be a screen
ANSWER = 15  # seconds for the other computer to open its window
GRACE = 6  # seconds to come back after it went away
LOOK_EVERY = 1  # seconds between looks at where the extra screen is


class SecondScreen:
    def __init__(self, host):
        self.host, self.backend = host, host.backend
        self.extra = getattr(host.backend, "extra_screen", lambda: None)()  # what makes one, where the system can
        self.id = None  # of the computer that is a screen, or is about to be
        self.status = "off"  # or "installing", "opening", "on"
        self.area = None
        self._looked = 0.0
        self._viewers = set()  # the connections that show it
        self._lock = asyncio.Lock()
        self._giving_up = None
        self._turns = 0  # how often it was turned on or off, to tell what is no longer wanted
        self._side = "right"  # of the desktop

    def view(self):
        return {"able": bool(self.extra), "id": self.id, "status": self.status}

    async def start(self):
        """Windows remembers its screens. If the last run ended before it could, take this one away."""
        if self.extra:
            await self._off()

    def turn(self, link, on):
        if not on:
            self.end()
            return
        if self.id == link.id:
            return
        if self.id:
            self.end()
        self.id, self.status, self.host.notice = link.id, "opening", None
        self.host.engine.spawn(self._start(link))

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

    def _tell(self, on):
        if link := self.host.links.get(self.id):
            link.connection.send("extend", on=on)

    def _give_up_in(self, seconds, why=None):
        self._keep()
        self._giving_up = self.host.engine.loop.call_later(seconds, self.end, why)

    def _keep(self):
        if self._giving_up:
            self._giving_up.cancel()
            self._giving_up = None

    def joined(self, link):
        """A computer has connected. Its window may still be open from before."""
        if self.id == link.id and self.status != "installing":
            self._tell(True)
        elif self.extra and link.speaks(SINCE):
            link.connection.send("extend", on=False)

    def end(self, why=None):
        self._keep()
        if not self.id:
            return
        self._tell(False)
        self.id, self.status = None, "off"
        self._turns += 1
        for connection in self._viewers:
            connection.writer.close()  # or it would get in the way of the next one
        self._viewers.clear()
        if why:
            self.host.notice = why
        self.host.engine.spawn(self._off())

    async def _off(self):
        async with self._lock:
            if self.id and self.status == "on":
                return  # wanted again
            self.area = None
            try:
                await asyncio.to_thread(self.extra.turn_off)
            except (ScreenError, OSError) as e:
                print(f"Second screen: {e}")

    async def stop(self):
        self._keep()
        if self.id:
            self._tell(False)
            self.id, self.status = None, "off"
        if self.extra:
            await self._off()

    # For the connection that shows it

    async def open(self, connection, id_, width):
        """Make it part of the desktop, as sharp as that computer asks for."""
        async with self._lock:
            link = self.host.links.get(id_)
            if not link or self.id != id_ or self.status == "installing":
                raise ScreenError("This is no longer a screen of the other computer.")
            self._keep()
            try:
                if not self.area:
                    size = width, round(width * link.height / link.width)
                    fresh = not self.host.config["screen_scaled"]  # later on it is up to the person
                    self.area = await asyncio.to_thread(
                        self.extra.turn_on, size, self._side, width / link.width if fresh else None)
                    if fresh:
                        self.host.config["screen_scaled"] = True
                self.status, self._looked = "on", time.monotonic()
                self.host._measured = 0.0  # the desktop has another size
                self._viewers.add(connection)
            except OSError as e:
                self.end(str(e))
                raise ScreenError(str(e)) from None
            except ScreenError as e:
                self.end(str(e))
                raise
            finally:
                if self.id == id_ and not self._viewers:  # it went away in the meantime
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
                self.area = area
                if not area:
                    self.end()
        if connection not in self._viewers or not self.area:
            raise ScreenError("The extra screen was turned off.")
        return self.area
