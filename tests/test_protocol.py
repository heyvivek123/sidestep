"""Cursor updates must flow evenly, on every system."""

import asyncio
import threading
import time

from sidestep import backends
from sidestep.protocol import Connection


class Writer:
    def __init__(self):
        self.sent = []
        self.transport = self

    def get_write_buffer_size(self):
        return 0

    def is_closing(self):
        return False

    def write(self, data):
        self.sent.append((time.perf_counter(), data))


def test_motion_is_smooth_and_ends_on_the_last_position(monkeypatch):
    try:
        backends.load()  # applies each system's timer settings
    except Exception:
        pass  # no display on this machine

    async def run():
        loop, writer = asyncio.get_running_loop(), Writer()
        connection = Connection(None, writer)

        def mouse():  # a 1000 Hz mouse, reported from the capture thread
            start = time.perf_counter()
            for n in range(1000):
                while time.perf_counter() < start + n / 1000:
                    time.sleep(0)
                loop.call_soon_threadsafe(connection.send_motion, n, n)

        thread = threading.Thread(target=mouse)
        thread.start()
        await asyncio.to_thread(thread.join)
        await asyncio.sleep(0.1)
        return writer.sent

    sent = asyncio.run(run())
    gaps = sorted(b[0] - a[0] for a, b in zip(sent, sent[1:]))
    print(f"{len(sent)} updates, median gap {gaps[len(gaps) // 2] * 1000:.1f} ms")
    assert b'"x":999' in sent[-1][1]
    assert 100 < len(sent) < 600
    assert gaps[len(gaps) // 2] < 0.008
