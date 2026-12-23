"""Finding and checking a new version, from a made-up release on this computer."""

import asyncio
import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from sidestep import updates
from sidestep.updates import UpdateError, Updates, number

FILE = b"new version" * 50_000


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setitem(updates.FILES, sys.platform, "new.bin")
    release = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = FILE if self.path == "/new.bin" else json.dumps(release).encode() if release else None
            self.send_response(200 if body else 404)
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

    yield SimpleNamespace(publish=publish, release=release, home=tmp_path)
    server.shutdown()


def make(site):
    found = Updates(SimpleNamespace(config=SimpleNamespace(dir=site.home)))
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


def test_explains_what_went_wrong(site):
    it = make(site)
    with pytest.raises(UpdateError, match="No versions"):
        asyncio.run(it.check())
    site.publish("v99.0.0")
    del site.release["assets"][0]["digest"]
    with pytest.raises(UpdateError, match="not ready"):
        asyncio.run(it.check())
    it.source = "http://127.0.0.1:9/"
    with pytest.raises(UpdateError, match="internet"):
        asyncio.run(it.check())
    assert it.status == "idle"
