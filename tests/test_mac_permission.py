"""The permission to move the mouse on a Mac."""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="needs macOS")


def test_the_list_is_called_what_settings_calls_it():
    from sidestep.backends.macos import _version, permission_name
    assert permission_name((26, 4)) == "Accessibility"
    assert permission_name((27, 2)) == "Device Control and Data Access"
    assert permission_name((27, 3)) == permission_name((28, 0)) == "System & App Protection Override"
    assert _version() >= (11, 0)


@pytest.mark.skipif(not os.environ.get("CI"), reason="changes a permission of this Mac")
@pytest.mark.parametrize("service", ["Accessibility", "PostEvent"])
def test_macos_knows_what_is_reset(service):
    done = subprocess.run(["tccutil", "reset", service, "com.apple.TextEdit"], capture_output=True, text=True)
    print(done.stdout, done.stderr)
    assert done.returncode == 0


def test_fixing_it_clears_only_its_own_entries(monkeypatch):
    from sidestep.backends import macos
    ran, asked = [], []
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(macos, "AXIsProcessTrusted", lambda: False)
    monkeypatch.setattr(macos, "AXIsProcessTrustedWithOptions", asked.append)
    monkeypatch.setattr(macos.subprocess, "run", lambda command, **_: ran.append(command))
    monkeypatch.setattr(macos.subprocess, "Popen", ran.append)
    macos.MacBackend.fix_problem(None)
    assert ran[:2] == [["tccutil", "reset", s, "com.sidestep.app"] for s in ("Accessibility", "PostEvent")]
    assert len(asked) == 1 and ran[2][0] == "open"
