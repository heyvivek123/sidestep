"""The website shows the real window of the app, so the copy must be the current one."""

import subprocess
import sys
from pathlib import Path


def test_the_window_on_the_website_is_the_current_one():
    script = Path(__file__).parents[1] / "packaging/website.py"
    done = subprocess.run([sys.executable, script, "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
