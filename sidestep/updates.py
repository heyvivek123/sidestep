"""Finds, checks and installs new versions of the app.

They come from the releases of this project on GitHub. A download is only used if it
matches the checksum GitHub lists for it.
"""

import asyncio
import contextlib
import hashlib
import json
import os
import plistlib
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__

SOURCE = "https://api.github.com/repos/heyvivek123/sidestep/releases/latest"
FILES = {"win32": "Rybbon-Setup.exe", "darwin": "Rybbon-Mac.dmg"}
FIRST = 20  # seconds after the start
EVERY = 24 * 3600
QUIET = 300  # seconds without use before a version is installed by itself
GLANCE = 15  # seconds between looks at whether it is in use
AGAIN = (1, 3)  # seconds until another try when GitHub cannot be reached, as Wi-Fi or a VPN may just be waking up
MAX_SIZE = 500 * 1024 * 1024

# Waits for the old copy to end, puts the new one in its place and opens it.
SWAP = """
tries=0
while kill -0 "$1" 2>/dev/null && [ $tries -lt 150 ]; do sleep 0.2; tries=$((tries + 1)); done
rm -rf "$3.old"
if mv "$3" "$3.old"; then
  if mv "$2" "$3"; then rm -rf "$3.old"; else mv "$3.old" "$3"; fi
fi
rm -rf "$2"
app=$3
shift 3
open "$app" --args "$@"
"""


class UpdateError(Exception):
    """A problem worth showing in the window as is."""


def number(version):
    """"v0.10.1" -> (0, 10, 1), so that versions compare in the right order."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(version))
    return tuple(map(int, found[1].split("."))) if found else ()


def _ask(url):
    """What is there, tried a few times."""
    for pause in (*AGAIN, None):
        try:
            with _open(url, 10) as reply:
                return reply.read(4 * 1024 * 1024)
        except urllib.error.HTTPError:
            raise
        except OSError as e:
            print(f"Looking for updates: {e!r}")
            if pause is None:
                raise
            time.sleep(pause)


def _why(problem):
    """What the person can do about a connection that did not work."""
    reason = getattr(problem, "reason", problem)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return ("The connection to GitHub is not trusted here. Check the date and time of this computer, "
                "and whether an antivirus or VPN looks into secure connections.")
    if isinstance(reason, socket.gaierror):
        return "This computer could not find GitHub. Check the internet connection, or a VPN if one is on."
    return "GitHub could not be reached. A firewall, antivirus or VPN may be in the way. Try again."


def _open(url, timeout=30):
    # The Python inside the Mac app does not know where the system keeps its certificates.
    context = ssl.create_default_context(cafile="/etc/ssl/cert.pem" if sys.platform == "darwin" else None)
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Rybbon"}),
                                  timeout=timeout, context=context)


def installed_app():
    """What an update replaces: the program folder on Windows, the app on a Mac. None if it cannot."""
    if not getattr(sys, "frozen", False):
        return None
    program = Path(sys.executable)
    if sys.platform == "win32":
        return program.parent if (program.parent / "Uninstall.exe").exists() else None
    app = program.parents[2]
    # macOS runs an app that was never moved out of its download from a hidden, read-only place.
    movable = app.suffix == ".app" and "/AppTranslocation/" not in str(app) and os.access(app.parent, os.W_OK)
    return app if movable else None


class Updates:
    def __init__(self, engine):
        self.engine = engine
        self.folder = engine.config.dir / "update"
        self.app = installed_app()
        self.source = os.environ.get("SIDESTEP_UPDATES", SOURCE)  # another one for testing
        self.found = None  # {"version", "url", "size", "sha256"} of a newer version
        self.status = "idle"  # or "checking", "downloading", "installing"
        self.checked = False
        self.error = None
        self.failed = None  # a version that did not install, so that it is not tried over and over
        self.moved = 0
        self.quit = lambda: None  # set by the app
        self.hidden = lambda: True
        self._look_back()

    def _look_back(self):
        """After an update: did it work?"""
        try:
            wanted = (self.folder / "version").read_text("utf-8")
            if number(wanted) > number(__version__):
                self.failed = wanted
                self.error = f"Version {wanted} could not be installed. Try again, or install it by hand."
        except OSError:
            pass
        shutil.rmtree(self.folder, ignore_errors=True)

    def state(self):
        return {
            "version": __version__, "able": self.app is not None, "status": self.status, "error": self.error,
            "checked": self.checked, "latest": self.found and self.found["version"],
            "progress": self.moved / self.found["size"] if self.found and self.status == "downloading" else 0,
        }

    async def watch(self):
        """Look for a new version now and then, and install it once nothing is in use."""
        await asyncio.sleep(FIRST)
        looked, used = None, time.monotonic()
        while True:
            now = time.monotonic()
            if self.status == "idle" and (looked is None or now - looked >= EVERY):
                if looked is not None:
                    self.failed = None  # another day, another try
                looked, error = now, self.error
                with contextlib.suppress(UpdateError):
                    await self.check()
                self.error = error  # nobody asked, so say nothing new, and keep what an update said
            if not self.wanted() or self.engine.in_use():
                used = now
            elif now - used >= QUIET:
                self.failed = self.found["version"]  # unless this copy is replaced
                self.engine.update_all(by_itself=True)
            await asyncio.sleep(GLANCE if self.wanted() else min(60, EVERY))

    def wanted(self):
        """Whether there is a version to install without being asked."""
        return bool(self.engine.config["auto_update"] and self.app and self.status == "idle"
                    and self.found and self.found["version"] != self.failed)

    async def check(self):
        self.status, self.error = "checking", None
        try:
            self.found = await asyncio.to_thread(self._latest)
            self.checked = True
        except UpdateError as e:
            self.error = str(e)
            raise
        finally:
            self.status = "idle"

    def _latest(self):
        try:
            release = json.loads(_ask(self.source))
            version = release["tag_name"]
            if number(version) <= number(__version__):
                return None
            file = next(f for f in release["assets"] if f["name"] == FILES.get(sys.platform))
            kind, _, digest = str(file["digest"]).partition(":")
            if kind != "sha256" or not 0 < file["size"] <= MAX_SIZE:
                raise ValueError
            return {"version": version.removeprefix("v"), "url": file["browser_download_url"],
                    "size": file["size"], "sha256": digest}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise UpdateError("No versions have been published yet.") from None
            print(f"Looking for updates: GitHub said {e.code}")
            if e.code in (403, 429):  # it counts everyone who shares this internet connection
                raise UpdateError("GitHub was asked too often from your internet connection. Try again in an hour.") from None
            raise UpdateError("The update server is not answering. Try again later.") from None
        except OSError as e:
            raise UpdateError(_why(e)) from None
        except (KeyError, TypeError, ValueError, StopIteration):
            raise UpdateError("The newest version is not ready for this computer yet. Try again later.") from None

    async def install(self):
        """Get the newest version, if there is one, and restart into it."""
        if self.status != "idle":
            return
        if not self.app:
            self.error = "This copy cannot update itself. Install the new version by hand."
            return
        try:
            try:
                await self.check()
            except UpdateError:
                if not self.found:
                    raise
                self.error = None  # what was found before will do, its checksum is known too
            if not self.found:
                return
            self.status, self.moved = "downloading", 0
            file = await asyncio.to_thread(self._download)
            self.status = "installing"
            await asyncio.to_thread(self._start_windows if sys.platform == "win32" else self._start_mac, file)
        except UpdateError as e:
            self.error, self.status = str(e), "idle"
        except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException) as e:
            print(f"The update failed: {e!r}")
            self.error, self.status = "The update could not be installed. Try again.", "idle"

    def _download(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir()
        path, digest = self.folder / FILES[sys.platform], hashlib.sha256()
        try:
            with _open(self.found["url"]) as reply, open(path, "wb") as f:
                while chunk := reply.read(256 * 1024):
                    self.moved += len(chunk)
                    if self.moved > self.found["size"]:
                        break
                    digest.update(chunk)
                    f.write(chunk)
        except OSError as e:
            raise UpdateError("The download stopped. Try again.") from e
        if self.moved != self.found["size"] or digest.hexdigest() != self.found["sha256"]:
            path.unlink()
            raise UpdateError("The download was damaged, so it was not installed. Try again.")
        (self.folder / "version").write_text(self.found["version"], "utf-8")
        return path

    def _start_windows(self, setup):
        """The installer closes this copy, replaces it and opens the new one."""
        subprocess.Popen(
            [str(setup), "/S", "/UPDATE", *(["/HIDDEN"] if self.hidden() else [])], close_fds=True,
            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)

    def _start_mac(self, image):
        mount, new = self.folder / "image", self.app.with_name(".Sidestep-new.app")
        mount.mkdir()
        run = lambda *command: subprocess.run(command, check=True, capture_output=True, timeout=120)
        run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(image))
        try:
            shutil.rmtree(new, ignore_errors=True)
            run("ditto", str(mount / "Sidestep.app"), str(new))
        finally:
            subprocess.run(["hdiutil", "detach", "-force", str(mount)], capture_output=True, timeout=60)
        run("codesign", "--verify", "--deep", "--strict", str(new))
        if plistlib.loads((new / "Contents/Info.plist").read_bytes())["CFBundleIdentifier"] != "com.sidestep.app":
            raise UpdateError("The download is not Rybbon, so it was not installed.")
        subprocess.Popen(
            ["/bin/sh", "-c", SWAP, "sh", str(os.getpid()), str(new), str(self.app), *(["--hidden"] if self.hidden() else [])],
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.5)
        self.quit()
