"""Input must be passed on quickly, also after the network has held it up."""

import asyncio
import socket
import sys
from types import SimpleNamespace

from sidestep import network
from sidestep.engine import Guest


def test_marking_a_connection_leaves_it_working():
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()) as sock:
            other, _ = server.accept()
            network.hurry(sock)
            if sys.platform == "darwin":
                assert sock.getsockopt(socket.SOL_SOCKET, 0x1116) == 4
            print("marked", network._flows)
            sock.sendall(b"hello")
            assert other.recv(5) == b"hello"
            other.close()


def test_calming_the_wifi_can_be_undone():
    wifi = network.CalmWifi()
    wifi.close()
    wifi.close()


def test_late_positions_are_skipped_but_order_and_drags_are_kept():
    done = []
    backend = SimpleNamespace(
        screen=lambda: (10, 0, 800, 600), move=lambda x, y: done.append((x, y)),
        button=lambda name, down: done.append((name, down)))

    async def run():
        guest = Guest(SimpleNamespace(config={}, backend=backend, loop=asyncio.get_running_loop()))
        guest.controlled_by = connection = object()

        async def arrive(*messages):  # together, as after a delay
            for kind, fields in messages:
                await guest._handle("host", connection, {"t": kind, **fields})
        moves = [("move", {"x": x, "y": 1}) for x in range(5)]
        press, release = (("button", {"name": "left", "down": down}) for down in (True, False))
        await arrive(*moves)
        await asyncio.sleep(0)
        assert done == [(14, 1)]
        done.clear()
        await arrive(*moves, press, *moves, release)
        await asyncio.sleep(0)
        assert done == [(14, 1), ("left", True), *((10 + x, 1) for x in range(5)), ("left", False)]
    asyncio.run(run())
