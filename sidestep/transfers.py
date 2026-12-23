"""Sending files and clipboard images between computers.

They travel on a connection of their own so the mouse never waits behind a big
file. The guest always opens it: to push something ("put"), or to collect what
the host has offered ("fetch").
"""

import asyncio
import io
import itertools
import re
import shutil
import time
from pathlib import Path

from .protocol import ProtocolError

CHUNK = 256 * 1024
STALLED_AFTER = 30
MAX_IMAGE = 64 * 1024 * 1024
KEEP = 8  # finished transfers listed in the window
RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10))}


class Transfer:
    _ids = itertools.count(1)

    def __init__(self, purpose, name, size, peer, incoming):
        self.id = next(self._ids)
        self.purpose, self.name, self.size = purpose, name, size
        self.peer, self.incoming = peer, incoming
        self.moved = 0
        self.status = "active"  # then "done" or "failed"
        self.error = None
        self.path = None

    def finish(self, error=None):
        if self.status == "active":
            self.status = "failed" if error else "done"
            self.error = error

    def state(self):
        return {key: getattr(self, key) for key in (
            "id", "name", "size", "peer", "incoming", "moved", "status", "error")}


def downloads_folder():
    folder = Path.home() / "Downloads"
    return folder if folder.is_dir() else Path.home()


def safe_name(name):
    """Turn a name from another computer into one that is safe on every system."""
    name = re.split(r"[/\\]", str(name))[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "_", name).strip(" .")
    stem, dot, extension = name.rpartition(".")
    if not stem:
        stem, dot, extension = name, "", ""
    if stem.split(".")[0].lower() in RESERVED:
        stem = "_" + stem
    extension = extension[:20]
    while len(stem.encode()) > 180:
        stem = stem[:-1]
    return stem + dot + extension or "file"


def reserve(folder, name):
    """Create an empty file under a free name and return its path."""
    path = folder / name
    for n in itertools.count(2):
        try:
            path.touch(exist_ok=False)
            return path
        except FileExistsError:
            stem, dot, extension = name.rpartition(".")
            path = folder / (f"{stem} ({n}).{extension}" if stem else f"{name} ({n})")


class Transfers:
    def __init__(self, engine):
        self.engine = engine
        self.all = []
        self.latest = 0.0  # when the window last finished handing us a file

    def add(self, *args):
        transfer = Transfer(*args)
        self.all.append(transfer)
        finished = [t for t in self.all if t.status != "active"]
        for old in finished[:-KEEP]:
            self.all.remove(old)
        return transfer

    def state(self):
        return [t.state() for t in reversed(self.all) if t.purpose == "file"]

    def busy(self):
        """Whether the window may still be reading files. Several go one after another."""
        return any(t.status == "active" for t in self.all) or time.monotonic() - self.latest < 5

    def clear(self):
        self.all = [t for t in self.all if t.status == "active"]

    def find(self, id_):
        return next((t for t in self.all if t.id == id_), None)

    async def send(self, connection, transfer, read):
        """Stream size bytes from read(n), a blocking function."""
        while transfer.moved < transfer.size:
            chunk = await asyncio.to_thread(read, min(CHUNK, transfer.size - transfer.moved))
            if not chunk:
                raise ProtocolError("The file could not be read to the end.")
            connection.writer.write(chunk)
            async with asyncio.timeout(STALLED_AFTER):
                await connection.writer.drain()
            transfer.moved += len(chunk)
        await connection.expect("done", 60)

    async def receive(self, connection, header, peer):
        """Take in a file or image announced by header, then confirm it."""
        purpose, size = header.get("purpose"), header.get("size")
        if purpose not in ("file", "image") or not isinstance(size, int) or size < 0:
            raise ProtocolError("malformed message")
        if purpose == "image":
            if size > MAX_IMAGE:
                raise ProtocolError("That image is too large.")
            buffer = io.BytesIO()
            transfer = self.add(purpose, "", size, peer, True)
            try:
                await self._pull(connection, transfer, buffer.write)
            except BaseException:
                transfer.finish("The connection dropped.")
                raise
            transfer.finish()
            connection.send("done")
            return buffer.getvalue()

        name = safe_name(header.get("name"))
        transfer = self.add(purpose, name, size, peer, True)
        folder = downloads_folder()
        final = partial = None
        try:
            if shutil.disk_usage(folder).free < size + 50 * 1024 * 1024:
                raise ProtocolError("There is not enough free space on the other computer.")
            final = reserve(folder, name)
            partial = reserve(folder, final.name + ".sidestep")
            with open(partial, "wb") as f:
                await self._pull(connection, transfer, f.write)
            partial.replace(final)
        except BaseException as e:
            for path in filter(None, (final, partial)):
                path.unlink(missing_ok=True)
            message = str(e) if isinstance(e, ProtocolError) else "The connection dropped."
            if isinstance(e, PermissionError):
                message = "Sidestep is not allowed to save to the Downloads folder on the other computer."
                transfer.finish(message)
                raise ProtocolError(message) from e
            transfer.finish(message)
            raise
        transfer.path, transfer.name = final, final.name
        transfer.finish()
        connection.send("done")
        return None

    @staticmethod
    async def _pull(connection, transfer, write):
        while transfer.moved < transfer.size:
            async with asyncio.timeout(STALLED_AFTER):
                chunk = await connection.reader.read(min(CHUNK, transfer.size - transfer.moved))
            if not chunk:
                raise EOFError
            await asyncio.to_thread(write, chunk)
            transfer.moved += len(chunk)


class Offer:
    """Something the host has announced and the guest will collect."""

    def __init__(self, transfer, read, target):
        self.transfer, self.read, self.target = transfer, read, target
        self.finished = asyncio.get_running_loop().create_future()
        self.taken = False
