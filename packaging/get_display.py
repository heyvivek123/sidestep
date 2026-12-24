"""Fetch the screen that Windows can have without a monitor, for using another computer as one.

It is the Virtual Display Driver (MIT licence), as signed and published by its authors. It ends up in
sidestep/backends/display/, from where the app and its installer take it.
"""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

PROJECT = "https://github.com/VirtualDrivers/Virtual-Display-Driver"
VERSION = "26.12.2"
SHA256 = "cbd79708437d8b431343f602e48cc80806f6d0238930adaa5e0f5ca26c2f18ce"
TARGET = Path(__file__).resolve().parent.parent / "sidestep/backends/display"


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as answer:
        return answer.read()


def main():
    data = fetch(f"{PROJECT}/releases/download/{VERSION}/VirtualDisplayDriver-x64.Driver.Only.zip")
    found = hashlib.sha256(data).hexdigest()
    if found != SHA256:
        raise SystemExit(f"The driver is not the one that was looked at: {found}")
    licence = fetch(f"{PROJECT.replace('github.com', 'raw.githubusercontent.com')}/{VERSION}/LICENSE")
    TARGET.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        for name in ("MttVDD.inf", "MttVDD.cat", "MttVDD.dll"):
            (TARGET / name).write_bytes(package.read(name))
    (TARGET / "LICENSE.txt").write_bytes(licence)
    print("Fetched", *(f"{f.name} ({f.stat().st_size})" for f in sorted(TARGET.iterdir())))


if __name__ == "__main__":
    main()
