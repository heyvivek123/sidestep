"""Sending files and clipboard images between computers.

They travel on a connection of their own so the mouse never waits behind a big
file. The guest always opens it: to push something ("put"), or to collect what
the host has offered ("fetch").
"""

import asyncio
import io
import itertools
import os
import re
import shutil
import sys
import time
from pathlib import Path

from .protocol import ProtocolError

CHUNK = 256 * 1024
STALLED_AFTER = 30
SIGN_OF_LIFE = 10  # seconds between the single bytes that a paused transfer goes on with, so that nobody gives up on it
MAX_IMAGE = 64 * 1024 * 1024
MAX_FILES = 20_000  # in one folder
KEEP = 12  # finished transfers listed in the window, as many as the ring on its Files page holds
RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10))}


class Transfer:
    _ids = itertools.count(1)

    def __init__(self, purpose, name, size, peer, incoming, files=None):
        self.id = next(self._ids)
        self.files = files  # for a folder: [path inside it, size] of each file
        self.purpose, self.name, self.size = purpose, name, size
        self.peer, self.incoming = peer, incoming
        self.moved = 0
        self.status = "active"  # then "done", "failed" or "stopped"
        self.error = None
        self.path = None
        self.other = None  # id of the computer on the other end
        self.theirs = None  # what a transfer that comes in is called where it comes from
        self.connection = None
        self.going = asyncio.Event()  # not set while it is paused
        self.going.set()

    def finish(self, error=None):
        if self.status == "active":
            self.status = "failed" if error else "done"
            self.error = error

    def stop(self, reason):
        """End it for good. Whoever waits for the connection finds it closed, and tidies up."""
        if self.status == "active":
            self.status, self.error = "stopped", reason
            self.going.set()
            if self.connection:
                self.connection.writer.transport.abort()

    def state(self):
        return {"files": None if self.files is None else sum(not path.endswith("/") for path, _ in self.files),
                "paused": not self.going.is_set(),
                **{key: getattr(self, key) for key in (
                    "id", "name", "size", "peer", "incoming", "moved", "status", "error")}}

    def header(self):
        """How the transfer is announced to the other computer."""
        header = {"purpose": self.purpose, "name": self.name, "size": self.size, "id": self.id}
        return header if self.files is None else {**header, "files": self.files}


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


def reserve(folder, name, create=lambda path: path.touch(exist_ok=False)):
    """Create an empty file, or a folder with create=Path.mkdir, under a free name and return its path."""
    path = folder / name
    for n in itertools.count(2):
        try:
            create(path)
            return path
        except FileExistsError:
            stem, dot, extension = name.rpartition(".")
            path = folder / (f"{stem} ({n}).{extension}" if stem else f"{name} ({n})")


def check_files(files, size):
    """Make sure that a list of a folder's files is what it should be."""
    if (not isinstance(files, list) or len(files) > MAX_FILES
            or not all(isinstance(f, list) and len(f) == 2 and isinstance(f[0], str) and type(f[1]) is int and f[1] >= 0
                       for f in files)
            or sum(f[1] for f in files) != size):
        raise ProtocolError("malformed message")
    return files


def _give_up(error):
    raise error


class FolderReader:
    """A folder on this computer as one stream: every file's contents, one after another."""

    def __init__(self, folder):
        self.name = folder.name or "Folder"
        self.files, self._paths, self._open, self._left = [], [], None, 0
        for where, folders, names in os.walk(folder, onerror=_give_up):
            folders.sort()
            inside = Path(where).relative_to(folder)
            kept = [n for n in sorted(names) if n != ".DS_Store" and (Path(where) / n).is_file()]
            if not kept and not folders and where != str(folder):
                self.files.append([inside.as_posix() + "/", 0])  # an empty folder
            for name in kept:
                path = Path(where) / name
                self.files.append([(inside / name).as_posix(), path.stat().st_size])
                self._paths.append(path)
                if len(self.files) > MAX_FILES:
                    raise ProtocolError(f"That folder has more than {MAX_FILES:,} files. Compress it first.")
        self.size = sum(size for _, size in self.files)
        self._sizes = [size for path, size in self.files if not path.endswith("/")]

    def read(self, n):
        while not self._left:
            self.close()
            if not self._paths:
                return b""
            self._left = self._sizes.pop(0)
            path = self._paths.pop(0)
            if self._left:
                self._open = open(path, "rb")
        data = self._open.read(min(n, self._left))  # nothing if the file has become shorter
        self._left -= len(data)
        return data

    def close(self):
        if self._open:
            self._open.close()
            self._open = None


class FolderWriter:
    """Puts such a stream back into files."""

    def __init__(self, folder, files):
        self.folder, self._files, self._open, self._left = folder, iter(files), None, 0

    def write(self, data):
        data = memoryview(data)
        while data:
            while not self._left:
                self._next()
            part = data[:self._left]
            self._open.write(part)
            self._left -= len(part)
            data = data[len(part):]

    def _next(self):
        """Begin the next file. Raises StopIteration after the last one."""
        self.close()
        path, self._left = next(self._files)
        *folders, name = [safe_name(part) for part in path.split("/")]
        where = self.folder.joinpath(*folders)
        where.mkdir(parents=True, exist_ok=True)
        if not path.endswith("/"):
            self._open = open(reserve(where, name), "wb")

    def finish(self):
        """Make the empty files and folders at the end."""
        try:
            while True:
                self._next()
        except StopIteration:
            pass

    def close(self):
        if self._open:
            self._open.close()
            self._open = None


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
        return [t.state() for t in reversed(self.all) if t.purpose != "image"]

    def busy(self):
        """Whether the window may still be reading files. Several go one after another."""
        return any(t.status == "active" for t in self.all) or time.monotonic() - self.latest < 5

    def clear(self):
        self.all = [t for t in self.all if t.status == "active"]

    def find(self, id_):
        return next((t for t in self.all if t.id == id_), None)

    def told(self, id_, message):
        """The computer on the other end pauses, continues or stops a transfer. It says whether that is one it sends."""
        incoming, name = bool(message.get("sent")), message.get("id")
        t = next((t for t in reversed(self.all) if t.other == id_ and t.incoming == incoming
                  and name == (t.theirs if incoming else t.id)), None)
        if not t:
            return
        if message.get("do") == "pause":
            t.going.clear() if t.status == "active" else None
        elif message.get("do") == "continue":
            t.going.set()
        elif message.get("do") == "stop":
            reason = f"Stopped on {t.peer}."
            t.stop(reason)
            if t.status == "failed":  # the closed connection was noticed first
                t.status, t.error = "stopped", reason

    async def send(self, connection, transfer, read):
        """Stream size bytes from read(n), a blocking function."""
        transfer.connection = connection
        while transfer.moved < transfer.size:
            most = CHUNK
            if not transfer.going.is_set():
                try:
                    async with asyncio.timeout(SIGN_OF_LIFE):
                        await transfer.going.wait()
                except TimeoutError:
                    most = 1
            if transfer.status != "active":
                raise EOFError
            chunk = await asyncio.to_thread(read, min(most, transfer.size - transfer.moved))
            if not chunk:
                raise ProtocolError("The file could not be read to the end.")
            connection.writer.write(chunk)
            async with asyncio.timeout(STALLED_AFTER):
                await connection.writer.drain()
            transfer.moved += len(chunk)
        await connection.expect("done", 60)

    async def receive(self, connection, header, peer, id_):
        """Take in a file or image announced by header, then confirm it."""
        purpose, size = header.get("purpose"), header.get("size")
        if purpose not in ("file", "folder", "image") or not isinstance(size, int) or size < 0:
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
        files = check_files(header.get("files"), size) if purpose == "folder" else None
        transfer = self.add(purpose, name, size, peer, True, files)
        transfer.other, transfer.theirs, transfer.connection = id_, header.get("id"), connection
        folder = downloads_folder()
        if files is not None and sys.platform == "win32":
            folder = Path("\\\\?\\" + str(folder.resolve()))  # allows paths longer than 260 characters
        final = partial = None
        try:
            if shutil.disk_usage(folder).free < size + 50 * 1024 * 1024:
                raise ProtocolError("There is not enough free space on the other computer.")
            if files is None:
                final = reserve(folder, name)
                partial = reserve(folder, final.name + ".sidestep")
                with open(partial, "wb") as f:
                    await self._pull(connection, transfer, f.write)
                partial.replace(final)
            else:
                final = reserve(folder, name, Path.mkdir)
                partial = reserve(folder, final.name + ".sidestep", Path.mkdir)
                writer = FolderWriter(partial, files)
                try:
                    await self._pull(connection, transfer, writer.write)
                    await asyncio.to_thread(writer.finish)
                finally:
                    writer.close()
                final.rmdir()
                partial.rename(final)
        except BaseException as e:
            for path in filter(None, (final, partial)):
                if files is None:
                    path.unlink(missing_ok=True)
                else:
                    shutil.rmtree(path, ignore_errors=True)
            message = str(e) if isinstance(e, ProtocolError) else "The connection dropped."
            if isinstance(e, PermissionError):
                message = "Rybbon is not allowed to save to the Downloads folder on the other computer."
                transfer.finish(message)
                raise ProtocolError(message) from e
            transfer.finish(message)
            raise
        transfer.path, transfer.name = downloads_folder() / final.name, final.name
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
        if transfer.status != "active":
            raise EOFError


class Offer:
    """Something the host has announced and the guest will collect."""

    def __init__(self, transfer, read, target):
        self.transfer, self.read, self.target = transfer, read, target
        self.finished = asyncio.get_running_loop().create_future()
        self.taken = False
