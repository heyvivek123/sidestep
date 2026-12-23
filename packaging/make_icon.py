"""Draws the app icon and writes it in every format the builds need."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).parent.parent
S = 1024


def draw():
    big = Image.new("RGBA", (S * 2, S * 2))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((200, 200, 1848, 1848), 370, fill="#0b6b50")
    # Two screens side by side, with the cursor crossing between them.
    d.rounded_rectangle((420, 640, 960, 1120), 60, outline="#8fd9bf", width=56)
    d.rounded_rectangle((1088, 640, 1628, 1120), 60, fill="#8fd9bf")
    arrow = [(890, 800), (890, 1500), (1050, 1350), (1150, 1580), (1270, 1528), (1170, 1305), (1390, 1290)]
    d.polygon(arrow, fill="white", outline="#0b6b50", width=36)
    return big.resize((S, S), Image.LANCZOS)


if __name__ == "__main__":
    icon = draw()
    icon.resize((256, 256), Image.LANCZOS).save(ROOT / "sidestep/ui/icon.png", optimize=True)
    icon.save(ROOT / "packaging/icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    icon.save(ROOT / "packaging/icon.icns")
