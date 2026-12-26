"""Copies the window of the app to the website, where docs/demo/demo.js stands in for the rest of the app.

It also puts a mark of its contents behind the name of every file that a page loads, as in site.css?v=1a2b3c4d. Browsers keep
files for a while, and would otherwise draw a new page with the old look.

Usage: python packaging/website.py          after every change to sidestep/ui or docs
       python packaging/website.py --check  fails if that was forgotten
"""

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI, DOCS = ROOT / "sidestep/ui", ROOT / "docs"
DEMO = DOCS / "demo"
FILES = ("shared.css", "app.css", "app.js", "common.js", "devices.js", "graphs.js", "orbs.js", "maker.js", "quick.js", "index.html", "quick.html")
LOADED = re.compile(r'\b((?:data-)?src|srcset|data-dark|href)="(/?(?:[\w-]+/)*[\w-]+\.(?:css|js|webp|html))(?:\?v=\w+)?"')


def made():
    version = (ROOT / "sidestep/__init__.py").read_text("utf-8").split('"')[-2]
    stand_in = f'<script>const VERSION = "{version}";</script>\n<script src="demo.js"></script>\n<script src="common.js">'
    done = {}

    def stamp(text, folder):
        def mark(m):
            path = DOCS / m[2][1:] if m[2][0] == "/" else folder / m[2]
            if m[1] == "href" and path.suffix == ".html":
                return m[0]  # a link to a page
            data = done[path].encode() if path in done else path.read_bytes().replace(b"\r\n", b"\n")
            return f'{m[1]}="{m[2]}?v={hashlib.sha256(data).hexdigest()[:8]}"'
        return LOADED.sub(mark, text)

    for name in FILES:  # the pages come last, once what they load is known
        text = (UI / name).read_text("utf-8")
        text = text.replace("url(urbanist.woff2)", "url(../urbanist.woff2)").replace('href="icon.png"', 'href="../icon.png"')
        text = text.replace('<script src="common.js">', stand_in).replace("<title>", '<meta name="robots" content="noindex">\n<title>')
        done[DEMO / name] = stamp(text, DEMO) if name.endswith(".html") else text
    for page in sorted(DOCS.glob("*.html")):
        done[page] = stamp(page.read_text("utf-8"), DOCS)
    return done.items()


if __name__ == "__main__":
    old = [str(path.relative_to(DOCS)) for path, text in made() if not path.exists() or path.read_text("utf-8") != text]
    if "--check" in sys.argv:
        sys.exit(f"Run python packaging/website.py: {', '.join(old)}" if old else 0)
    for path, text in made():
        path.write_text(text, "utf-8", newline="\n")
    print("Updated:", ", ".join(old) or "nothing")
