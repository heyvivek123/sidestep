"""The light at the edge of the screen: where it goes, and that it can be seen."""

import sys
import threading
import time

import pytest

from sidestep import light
from sidestep.config import LOOKS


@pytest.mark.parametrize("edge", light.OPPOSITE)
@pytest.mark.parametrize("at", (1, 300, 799))
def test_it_goes_once_around_the_screen(edge, at):
    width, height = 1400, 800
    found = light.pieces(width, height, edge, at)
    assert sum(abs(b - a) for _, a, b, _ in found) == 2 * (width + height)
    lit = {name: [] for name in light.OPPOSITE}
    for name, a, b, _ in found:
        lit[name].append((min(a, b), max(a, b)))
    for name, parts in lit.items():  # every side, with no gap and nothing twice
        parts.sort()
        assert parts[0][0] == 0 and parts[-1][1] == (width if name in ("up", "down") else height)
        assert all(a[1] == b[0] for a, b in zip(parts, parts[1:]))
    # Each way, a side begins where the one before it ended.
    for one, two in zip(found, found[1:]):
        assert two[3] in (0, one[3] + abs(one[2] - one[1]))
    assert [p for p in found if p[3] == 0][0][:2] == (edge, at)


def test_how_it_moves_and_fades():
    steps = [light.ease(n / 100) for n in range(101)]
    assert steps == sorted(steps) and steps[0] < .001 and steps[-1] > .999
    assert light.strength(0) == light.strength(1) == 0 and light.strength(.3) == 1
    assert max(abs(light.strength(n / 200) - light.strength((n + 1) / 200)) for n in range(200)) < .1


def test_the_strip_has_soft_ends_and_lies_along_each_side():
    assert set(light.COLOURS) == set(LOOKS)
    for look in LOOKS:
        image = light.strip(look, 400, 80, 100)
        alpha = image.getchannel("A")
        assert image.size == (480, 100)
        assert max(alpha.crop((0, 0, 2, 100)).getextrema()[1], alpha.crop((478, 0, 480, 100)).getextrema()[1],
                   alpha.crop((0, 99, 480, 100)).getextrema()[1]) < 8
        assert alpha.getpixel((400, 0)) > 200
        assert all(c <= a + 1 for *colour, a in (image.getpixel((x, 0)) for x in range(0, 480, 7)) for c in colour)
    for edge in light.OPPOSITE:
        for forward in (True, False):
            lying = light.turned(image, edge, forward).getchannel("A")
            along, width = 400 if forward else 79, lying.width
            spot = {"up": (along, 0), "down": (along, 99), "left": (0, along), "right": (width - 1, along)}[edge]
            assert lying.getpixel(spot) > 200, (edge, forward)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_it_can_be_seen_on_windows():
    from PIL import ImageChops, ImageGrab

    def look():
        return ImageGrab.grab(include_layered_windows=True).convert("RGB")

    before, said = look(), []
    thread = threading.Thread(target=lambda: said.append(light._windows("left", (5, 300), "pink", True)))
    thread.start()
    time.sleep(light.SECONDS * .3)
    during = look()
    thread.join()
    print(said)
    change = ImageChops.difference(before, during).convert("L")
    width, height = change.size
    sides = [(0, 0, 3, height), (0, 0, width, 3), (0, height - 3, width, height)]
    assert all(change.crop(side).getextrema()[1] > 60 for side in sides)
    assert change.crop((width // 3, height // 3, width * 2 // 3, height * 2 // 3)).getextrema()[1] < 60
    assert int(said[0].split()[0]) > 40
    time.sleep(.2)
    assert ImageChops.difference(before, look()).convert("L").crop((0, 0, 3, height // 2)).getextrema()[1] < 30
