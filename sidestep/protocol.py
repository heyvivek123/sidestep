"""Length-prefixed JSON messages over TLS, plus LAN discovery packets."""

import asyncio
import json
import struct

from . import looks

VERSION = 3
MAX_MESSAGE = 8 * 1024 * 1024
MAX_HANDSHAKE = 16 * 1024
MAX_CLIPBOARD = 1024 * 1024
PING_EVERY = 2.0
DEAD_AFTER = 6.0
DISCOVERY_PORT = 24851
MOTION_INTERVAL = 0.002
CONGESTED = 64 * 1024


class ProtocolError(Exception):
    pass


class Connection:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self._motion = None
        self._timer = None
        self._last_motion = 0.0
        self.limit = MAX_HANDSHAKE
        self.plain = False  # whether the other end knows only the gradients that Rybbon has

    def send(self, kind, **fields):
        """Queue a message. Pending mouse motion always goes out first."""
        self._flush_motion()
        self._write({"t": kind, **fields})

    def send_motion(self, x, y):
        """Send a mouse position, at most one per MOTION_INTERVAL.

        A position goes out at once when the last one is old enough. Only the end
        of a burst waits for a timer, because timers can be late by 15 ms on Windows.
        """
        self._motion = (x, y)
        loop = asyncio.get_running_loop()
        congested = self.writer.transport.get_write_buffer_size() > CONGESTED
        wait = self._last_motion + MOTION_INTERVAL - loop.time()
        if not congested and wait <= 0:
            self._flush_motion()
        elif self._timer is None:
            self._timer = loop.call_later(max(wait, 0), self._motion_due)

    def _motion_due(self):
        self._timer = None
        if self._motion and self.writer.transport.get_write_buffer_size() > CONGESTED:
            self._timer = asyncio.get_running_loop().call_later(0.05, self._motion_due)
            return
        self._flush_motion()

    def _flush_motion(self):
        if self._motion:
            x, y = self._motion
            self._motion = None
            self._last_motion = asyncio.get_running_loop().time()
            self._write({"t": "move", "x": x, "y": y})

    def _write(self, message):
        if not self.writer.is_closing():
            text = json.dumps(message, separators=(",", ":"))
            raw = (looks.plain(text) if self.plain else text).encode()
            self.writer.write(struct.pack(">I", len(raw)) + raw)

    async def receive(self, timeout=DEAD_AFTER):
        async with asyncio.timeout(timeout):
            size = struct.unpack(">I", await self.reader.readexactly(4))[0]
            if size > self.limit:
                raise ProtocolError("message too large")
            raw = await self.reader.readexactly(size)
        try:
            message = json.loads(raw)
        except ValueError as e:
            raise ProtocolError("malformed message") from e
        if not isinstance(message, dict) or not isinstance(message.get("t"), str):
            raise ProtocolError("malformed message")
        return message

    async def expect(self, kind, timeout=10):
        message = await self.receive(timeout)
        if message["t"] == "error":
            raise ProtocolError(str(message.get("message", "refused"))[:200])
        if message["t"] != kind:
            raise ProtocolError(f"expected {kind}, got {message['t']}")
        return message

    async def close(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.writer.close()
        try:
            async with asyncio.timeout(1):
                await self.writer.wait_closed()
        except (OSError, TimeoutError):
            pass


async def keep_alive(connection):
    while True:
        await asyncio.sleep(PING_EVERY)
        connection.send("ping")
