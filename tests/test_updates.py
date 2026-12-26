"""Finding and checking a new version, from a made-up release on this computer."""

import asyncio
import hashlib
import json
import socket
import ssl
import sys
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from sidestep import updates
from sidestep.updates import UpdateError, Updates, number

FILE = b"new version" * 50_000


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setitem(updates.FILES, sys.platform, "new.bin")
    release, busy = {}, []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = FILE if self.path == "/new.bin" else json.dumps(release).encode() if release else None
            if busy and self.path != "/new.bin":
                body = None  # as GitHub answers for a while, once it was asked too often
            self.send_response(200 if body else busy[0] if busy else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"
    monkeypatch.setenv("SIDESTEP_UPDATES", address + "latest")

    def publish(version, data=FILE):
        release.update(tag_name=version, assets=[{
            "name": "new.bin", "size": len(FILE), "browser_download_url": address + "new.bin",
            "digest": "sha256:" + hashlib.sha256(data).hexdigest()}])

    yield SimpleNamespace(publish=publish, release=release, busy=busy, home=tmp_path)
    server.shutdown()


class Settings(dict):
    def __init__(self, folder):
        super().__init__(auto_update=True)
        self.dir = folder


def make(site):
    found = Updates(SimpleNamespace(config=Settings(site.home), in_use=lambda: False))
    found.app = site.home
    found.started = []
    found._start_windows = found._start_mac = lambda file: found.started.append(file.read_bytes())
    return found


def test_versions_compare_as_numbers():
    assert number("v0.10.0") > number("0.9.3") > number("0.9")
    assert number("newest") == ()


def test_installs_a_newer_version(site):
    site.publish("v99.1.0")
    it = make(site)
    asyncio.run(it.check())
    assert it.state()["latest"] == "99.1.0"
    asyncio.run(it.install())
    assert it.started == [FILE] and it.error is None and it.status == "installing"
    # The next start still finds the old version, so it did not work.
    assert "99.1.0 could not be installed" in make(site).error
    assert make(site).error is None


def test_installs_what_it_has_found_while_github_does_not_answer(site):
    site.publish("v99.1.0")
    it = make(site)
    asyncio.run(it.check())
    site.busy.append(403)
    asyncio.run(it.install())
    assert it.started == [FILE] and it.error is None
    nothing = make(site)
    nothing.error = None
    asyncio.run(nothing.install())
    assert "in an hour" in nothing.error and not nothing.started
    site.busy[0] = 503
    asyncio.run(nothing.install())
    assert "not answering" in nothing.error and nothing.status == "idle"


def test_looking_by_itself_keeps_what_the_last_update_said(site, monkeypatch):
    monkeypatch.setattr(updates, "FIRST", 0)
    it = make(site)

    async def look():
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(it.watch(), 0.5)

    asyncio.run(look())
    assert it.error is None  # there is no release at all, but nobody asked
    it.error = "It could not be installed."
    site.publish("v99.0.0")
    asyncio.run(look())
    assert it.state()["latest"] == "99.0.0" and it.error == "It could not be installed."


def test_installs_by_itself_only_while_nothing_is_in_use(site, monkeypatch):
    monkeypatch.setattr(updates, "FIRST", 0)
    monkeypatch.setattr(updates, "QUIET", .2)
    monkeypatch.setattr(updates, "GLANCE", .02)
    site.publish("v99.0.0")

    def watch(it, busy=lambda: False, seconds=.6):
        asked = []
        it.engine.in_use, it.engine.update_all = busy, lambda by_itself: asked.append(by_itself)

        async def look():
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(it.watch(), seconds)
        asyncio.run(look())
        return asked

    assert watch(make(site)) == [True]  # once, not over and over
    assert not watch(make(site), busy=lambda: True)
    turns = iter(range(10**6))
    assert not watch(make(site), busy=lambda: next(turns) % 5 == 0)  # never quiet for long enough
    off = make(site)
    off.engine.config["auto_update"] = False
    assert not watch(off) and off.state()["latest"] == "99.0.0"
    site.home.joinpath("update").mkdir()
    site.home.joinpath("update/version").write_text("99.0.0")
    failed = make(site)
    assert "could not be installed" in failed.error and not watch(failed)


def test_ignores_the_same_or_an_older_version(site):
    for version in (updates.__version__, "0.1.0", "v0.1", "nonsense"):
        site.publish(version)
        it = make(site)
        asyncio.run(it.install())
        assert it.found is None and not it.started


def test_refuses_a_download_that_does_not_match(site):
    site.publish("v99.0.0", data=b"something else")
    it = make(site)
    asyncio.run(it.install())
    assert "damaged" in it.error and not it.started and it.status == "idle"


def test_explains_what_went_wrong(site, monkeypatch):
    monkeypatch.setattr(updates, "AGAIN", (0, 0))
    it = make(site)
    with pytest.raises(UpdateError, match="No versions"):
        asyncio.run(it.check())
    site.publish("v99.0.0")
    del site.release["assets"][0]["digest"]
    with pytest.raises(UpdateError, match="not ready"):
        asyncio.run(it.check())
    it.source = "http://127.0.0.1:9/"
    with pytest.raises(UpdateError, match="could not be reached"):
        asyncio.run(it.check())
    assert it.status == "idle"


def test_a_connection_that_fails_is_tried_again_and_explained(site, monkeypatch):
    site.publish("v99.0")
    monkeypatch.setattr(updates, "AGAIN", (0, 0))
    problems, real = [], updates._open

    def flaky(url, *more):
        if problems:
            raise urllib.error.URLError(problems.pop())
        return real(url, *more)
    monkeypatch.setattr(updates, "_open", flaky)
    found = make(site)
    problems += [ConnectionResetError(), TimeoutError()]
    asyncio.run(found.check())
    assert found.found["version"] == "99.0"
    for problem, said in ((socket.gaierror(), "could not find GitHub"), (ssl.SSLCertVerificationError(), "date and time"),
                          (ConnectionResetError(), "firewall")):
        problems += [problem] * 3
        with pytest.raises(UpdateError, match=said):
            asyncio.run(found.check())
