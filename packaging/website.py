"""Copies the window of the app to the website, where docs/demo/demo.js stands in for the rest of the app.

Usage: python packaging/website.py          after every change to sidestep/ui
       python packaging/website.py --check  fails if that was forgotten
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI, DEMO = ROOT / "sidestep/ui", ROOT / "docs/demo"
FILES = ("shared.css", "app.css", "app.js", "common.js", "devices.js", "graphs.js", "quick.js", "index.html", "quick.html")


def made():
    version = (ROOT / "sidestep/__init__.py").read_text("utf-8").split('"')[-2]
    stand_in = f'<script>const VERSION = "{version}";</script>\n<script src="demo.js"></script>\n<script src="common.js">'
    for name in FILES:
        text = (UI / name).read_text("utf-8")
        text = text.replace("url(urbanist.woff2)", "url(../urbanist.woff2)").replace('href="icon.png"', 'href="../icon.png"')
        text = text.replace('<script src="common.js">', stand_in).replace("<title>", '<meta name="robots" content="noindex">\n<title>')
        yield DEMO / name, text


if __name__ == "__main__":
    old = [path.name for path, text in made() if not path.exists() or path.read_text("utf-8") != text]
    if "--check" in sys.argv:
        sys.exit(f"Run python packaging/website.py: {', '.join(old)}" if old else 0)
    for path, text in made():
        path.write_text(text, "utf-8", newline="\n")
    print("Updated:", ", ".join(old) or "nothing")
