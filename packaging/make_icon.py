"""Draws the app icon and writes it in every format the builds need.

The name is drawn with one thick round pen, in letters that touch. Under 48 pixels nobody could read
six letters, so the small sizes show the first one.

macOS 26 and later take Rybbon.icon, which holds the letters alone: the system draws the white shape under them.
In any older format it would put a grey rim around the icon and a shadow under the letters. icon.json asks for neither.
"""

from math import cos, radians, sin
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).parent.parent
S = 1024
BIG = 4  # drawn this much larger, for smooth edges
INK, PAPER, EDGE = "#17181c", "#ffffff", "#dcdfe3"
X, UP, DOWN = 210, 175, 150  # from the middle of the pen: height of an o, and what a b and a y add to it


def arc(x, y, rx, ry, start, end):
    """Clockwise from the right, in degrees."""
    steps = [start + (end - start) * i / 60 for i in range(61)]
    return [(x + rx * cos(radians(a)), y + ry * sin(radians(a))) for a in steps]


def bowl(x):
    return arc(x + X / 2, -X / 2, X / 2, X / 2, 0, 360)


# Each letter: its strokes from the base line up, and how far it moves the pen.
LETTERS = {
    "r": ([[(0, 0), *arc(X * .5, -X * .5, X * .5, X * .5, 180, 290)]], X * .7),
    "y": ([[(0, -X), (0, -X * .47), *arc(X * .44, -X * .44, X * .44, X * .44, 180, 0)], [(X * .88, -X), (X * .88, DOWN * .28)],
           arc(X * .44, DOWN * .28, X * .44, DOWN * .72, 0, 128)], X * .88),
    "b": ([[(0, -X - UP), (0, -X / 2)], bowl(0)], X),
    "o": ([bowl(0)], X),
    "n": ([[(0, 0), *arc(X * .44, -X * .56, X * .44, X * .44, 180, 360), (X * .88, 0)]], X * .88),
}


def write(word, pen, gap):
    """The word as strokes around 0, 0."""
    strokes, x = [], 0
    for letter in word:
        parts, width = LETTERS[letter]
        strokes += [[(x + px, py) for px, py in part] for part in parts]
        x += width + pen + gap
    xs, ys = zip(*(p for s in strokes for p in s))
    middle, centre = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return [[(px - middle, py - centre) for px, py in s] for s in strokes], max(xs) - min(xs) + pen


def draw(word="rybbon", pen=106, gap=-16, width=700, paper=True):
    image = Image.new("RGBA", (S * BIG, S * BIG))
    d = ImageDraw.Draw(image)
    if paper:  # the thin edge keeps a white icon visible on a white desktop
        d.rounded_rectangle([n * BIG for n in (100, 100, 924, 924)], 186 * BIG, fill=PAPER, outline=EDGE, width=6 * BIG)
    strokes, wide = write(word, pen, gap)
    k = width / wide * BIG
    half = pen / 2 * k
    for stroke in strokes:
        points = [(S / 2 * BIG + x * k, S / 2 * BIG + y * k) for x, y in stroke]
        d.line(points, fill=INK, width=round(2 * half))
        for x, y in points:
            d.ellipse((x - half, y - half, x + half, y + half), fill=INK)
    return image.resize((S, S), Image.LANCZOS)


def menu_bar():
    """For the menu bar of a Mac: a tile with the first letter cut out. Only what is solid counts, macOS gives it its colour."""
    tile = Image.new("L", (S, S))
    ImageDraw.Draw(tile).rounded_rectangle((57, 57, S - 58, S - 58), 222, fill=255)
    image = Image.new("RGBA", (S, S), "black")
    image.putalpha(ImageChops.subtract(tile, draw("r", pen=118, width=390, paper=False).getchannel("A")))
    return image


if __name__ == "__main__":
    full, small = draw(), draw("r", pen=118, width=390)
    at = lambda n: (full if n >= 48 else small).resize((n, n), Image.LANCZOS)
    # In browser tabs and beside the clock.
    for path in ("sidestep/ui/icon.png", "docs/icon.png"):
        small.resize((256, 256), Image.LANCZOS).save(ROOT / path, optimize=True)
    menu_bar().resize((54, 54), Image.LANCZOS).save(ROOT / "sidestep/ui/menu.png", optimize=True)
    sizes = (16, 24, 32, 48, 64, 128, 256)
    at(256).save(ROOT / "packaging/icon.ico", sizes=[(n, n) for n in sizes], append_images=[at(n) for n in sizes[:-1]])
    draw(width=870, paper=False).save(ROOT / "packaging/Rybbon.icon/Assets/rybbon.png", optimize=True)
    full.save(ROOT / "packaging/icon.icns", append_images=[at(n) for n in (32, 64, 128, 256, 512)])
