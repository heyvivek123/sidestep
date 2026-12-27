"""Fetch VB-CABLE, through which other programs on Windows use a shared microphone.

It is donationware by VB-Audio (www.vb-cable.com), who let free programs pass on the package as it is, as long as people
can see whose it is. So nothing in it is changed, and it is not kept in this repository. It ends up in
sidestep/backends/cable/, from where the app and its installer take it.
"""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

SOURCE = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip"
SHA256 = "b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb"
TARGET = Path(__file__).resolve().parent.parent / "sidestep/backends/cable"


def main():
    with urllib.request.urlopen(SOURCE, timeout=60) as answer:
        data = answer.read()
    package = zipfile.ZipFile(io.BytesIO(data))
    print("\n".join(f"{f.file_size:>9} {f.filename}" for f in package.infolist()))
    found = hashlib.sha256(data).hexdigest()
    if found != SHA256:
        raise SystemExit(f"VB-CABLE is not the one that was looked at: {found}")
    package.extractall(TARGET)


if __name__ == "__main__":
    main()
