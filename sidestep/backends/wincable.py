"""VB-CABLE by VB-Audio, through which other programs on Windows use a shared microphone.

Rybbon brings its package along unchanged. Only an administrator can install it. It stays when Rybbon goes, as other
programs may use it by then; Windows lists it among the installed apps.
"""

import subprocess
import time
from pathlib import Path

from .. import audio

SETUP = Path(__file__).parent / "cable" / "VBCABLE_Setup_x64.exe"
APPEARS = 20  # seconds, after which Windows has to restart first


def install():
    """As an administrator: install it, and keep the sound of this PC where it was."""
    if audio.has_cable():
        return
    before = audio.main_output()
    subprocess.run([SETUP, "-i", "-h"], cwd=SETUP.parent, timeout=150)
    end = time.monotonic() + APPEARS
    while not audio.has_cable():
        if time.monotonic() > end:
            return
        time.sleep(.5)
    time.sleep(2)  # Windows can make a new device the main one, a moment after it appears
    if before and audio.main_output() != before:
        audio.play_through(before)
