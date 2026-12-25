"""How a Windows screen becomes video: what works at the same time, and which way of making it is chosen. Without Windows."""

import sys
import threading
import time
from types import SimpleNamespace

import pytest

from sidestep.backends import winscreen
from sidestep.backends.winscreen import WAYS, Camera
from sidestep.video import RATE, REPEATS, bitrate


pytestmark = pytest.mark.skipif(sys.platform == "darwin", reason="the Macs of GitHub stop now and then, and this is about time")


class Chip:
    """A graphics chip and what it shows, and how long everything takes there."""
    name = "One", b"1"
    fetch, make, every = .001, {}, 1 / RATE  # seconds: to fetch a picture, to make it part of the video by way, between changes
    broken = ()  # ways that do not work at all
    still = False
    held = 0  # pictures that have not been freed
    log = []


class Duplication:
    size = 2560, 1600

    def __init__(self, area):
        self.chip, self.texture, self.shown = Chip.name, None, -1  # the first picture is there at once

    def on_chip(self):
        self.texture = object()
        return None, self.texture

    def grab(self, timeout):
        end = time.monotonic() + timeout
        while True:
            now = 0 if Chip.still else int(time.monotonic() / Chip.every)
            if now != self.shown:
                self.shown = now
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(.0003)

    def read(self, use):
        return use(0, 0)

    def close(self):
        pass


class Picture:
    def __init__(self, number):
        self.number = number
        Chip.held += 1

    def free(self):
        Chip.held -= 1


class Encoder:
    def __init__(self, source, width, codec, hardware, on_chip=None, chip=None):
        assert chip == Chip.name[1]
        self.way, self.size, self.how, self.bits, self.worked = (codec, hardware, bool(on_chip)), source, "test", 5, False
        if self.way in Chip.broken:
            raise OSError("it does not")
        Chip.log.append(self.way)
        self.count, self.newest, self.busy = 0, None, threading.Lock()

    def fetch(self, address=0, pitch=0):
        time.sleep(Chip.fetch)
        self.count += 1
        self.newest = self.count
        return Picture(self.count)

    fetch_texture = fetch

    def last(self):
        return Picture(self.newest)

    def limit(self, bits):
        self.bits = bits

    def make(self, picture, key):
        assert self.busy.acquire(blocking=False), "two at once"
        try:
            time.sleep(Chip.make.get(self.way, .002))
            if Chip.make.get("fails"):
                Chip.make["fails"] -= 1
                raise OSError("for once")
            self.worked = True
            return [SimpleNamespace(number=picture.number, key=key, way=self.way, bits=self.bits, took=0, data=b"")]
        finally:
            picture.free()
            self.busy.release()

    def close(self):
        assert self.busy.acquire(blocking=False), "closed while it works"


@pytest.fixture
def camera(monkeypatch):
    monkeypatch.setattr(winscreen, "_Duplication", Duplication)
    monkeypatch.setattr(winscreen, "_monitor", lambda point: (0, 0, 2560, 1600))
    monkeypatch.setitem(sys.modules, "sidestep.backends.winvideo", SimpleNamespace(Encoder=Encoder))
    monkeypatch.setattr(winscreen, "_paces", {})
    monkeypatch.setattr(winscreen, "_failed", winscreen.Counter())
    for name, value in (("name", ("One", b"1")), ("fetch", .001), ("make", {}), ("every", 1 / RATE), ("broken", ()), ("still", False), ("held", 0), ("log", [])):
        monkeypatch.setattr(Chip, name, value)
    made = Camera(2560, None, ("hevc", "h264"))
    yield made
    made.close()
    assert Chip.held == 0, "pictures were kept"


def film(camera, seconds):
    packets, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        packets += camera.take(.5) or []
    return packets


def test_the_next_picture_is_fetched_while_one_is_made(camera):
    """Each takes 14 ms here and the other 13. One after the other that would be 37 a second."""
    Chip.fetch, Chip.make = .014, dict.fromkeys(WAYS, .013)
    packets = film(camera, 1.5)
    assert len(packets) > 1.5 * 46, len(packets) / 1.5
    numbers = [p.number for p in packets]
    assert numbers == sorted(set(numbers)), "in another order, or twice"


def test_no_more_than_the_screen_shows(camera):
    Chip.every = 1 / 200
    packets = film(camera, 1)
    assert 45 < len(packets) < 66


def test_a_still_screen_gets_sharp_and_then_rests(camera):
    Chip.still = True
    packets = film(camera, 1.2)
    assert [p.number for p in packets] == [1] * (1 + REPEATS)
    begun = time.monotonic()
    assert camera.take(.2) is None and .15 < time.monotonic() - begun < .35
    camera.key, camera.bits = True, 3  # a new window needs a picture that stands by itself
    packet = camera.take(.5)[0]
    assert packet.key and packet.bits == bitrate(2560, 1600) and not camera.key  # nothing else needs the way there
    Chip.still = False
    assert {p.bits for p in film(camera, .3)[2:]} == {3}  # but what moves makes do with less


def test_the_quickest_way_stays(camera, capsys):
    hevc, h264, half = WAYS[0], WAYS[1], WAYS[2]
    Chip.make = {hevc: .024, h264: .008}
    packets = film(camera, 3.2)
    assert Chip.log == [hevc, h264] and packets[-1].way == h264
    assert "to make it part of the video" in capsys.readouterr().out
    # What was found out holds for the next one that looks, at this size.
    again = Camera(2560, None, ("hevc", "h264"))
    assert again.take(.5)[0].way == h264
    again.close()
    # But not for a screen that belongs to another graphics chip.
    Chip.name = "Two", b"2"
    other = Camera(2560, None, ("hevc", "h264"))
    assert other.take(.5)[0].way == hevc
    other.close()


@pytest.mark.parametrize("pace, ways", [(.023, 2), (.03, 5)])
def test_the_processor_only_helps_out_where_the_chip_is_far_too_slow(camera, pace, ways):
    paces = winscreen._paces
    camera._ways = list(WAYS)
    for tried in range(9):
        way = camera._best()
        if (camera._from.chip, camera._size(), way) in paces:
            break
        paces[camera._from.chip, camera._size(), way] = pace + (tried > 0) * .001
    assert len(paces) == ways and way == WAYS[0]


def test_a_way_that_does_not_work_is_left_out(camera):
    Chip.broken = WAYS[0], WAYS[2]
    assert film(camera, .4)[-1].way == WAYS[1]
    assert Chip.log == [WAYS[1]]


def test_a_way_that_has_worked_gets_more_chances(camera):
    assert film(camera, .3)
    for times in range(1, 4):
        Chip.make = {"fails": 1}
        way = film(camera, .3)[-1].way
        assert way == (WAYS[0] if times < winscreen.ENDURED else WAYS[1]), times


class Copies(Duplication):
    def __init__(self, area):
        super().__init__(area)
        self.chip = "none", b""


@pytest.mark.parametrize("code, back", [(0x887A0004, False), (0x80070057, True)])
def test_the_slower_way_makes_video_too(camera, monkeypatch, code, back):
    """And goes back to the quick one when that was only in the way for a moment."""
    class Refused(Duplication):
        def __init__(self, area):
            raise winscreen.Failed("not now", code)
    monkeypatch.setattr(winscreen, "_Copies", Copies)
    monkeypatch.setattr(winscreen, "_Duplication", Refused)
    slow = Camera(2560, None, ("hevc", "h264"))
    monkeypatch.setattr(Encoder, "__init__", lambda self, *args, real=Encoder.__init__: real(self, *args[:5], Chip.name[1]))
    packets = film(slow, .8)
    assert len(packets) > 40 and packets[-1].way == WAYS[2] and "not now" in slow._encoder.how
    monkeypatch.setattr(winscreen, "_Duplication", Duplication)
    assert film(slow, .8)[-1].way == (WAYS[0] if back else WAYS[2])
    slow.close()
