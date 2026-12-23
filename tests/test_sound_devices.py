"""Real sound through a virtual cable. Run by .github/workflows/sound.yml."""

import array
import math
import os
import subprocess
import sys
import time

import pytest

if not os.environ.get("SIDESTEP_SOUND_TEST"):
    pytest.skip("needs a virtual sound cable as the default device", allow_module_level=True)

import faulthandler

faulthandler.dump_traceback_later(60, exit=True)

from sidestep import audio
from sidestep.audio import MS

TONE = """
import array, math, miniaudio, time
def sound():
    n, t = (yield b""), 0
    while True:
        a = array.array("h", (int(9000 * math.sin((t + i) * 2 * math.pi * 440 / 48000)) for i in range(n) for _ in "LR"))
        t += n
        n = yield a
g = sound(); next(g)
d = miniaudio.PlaybackDevice(miniaudio.SampleFormat.SIGNED16, 2, 48000, 20)
d.start(g); print("playing", flush=True); time.sleep(30)
"""


@pytest.fixture(autouse=True)
def cable_is_main():
    """As it is after installing VB-CABLE, whatever the test before did."""
    ma = audio._library()
    name = next(n for n, _, _ in audio._outputs(ma) if audio.CABLE[1] in n)
    if not audio.outputs()["leaks"]:
        audio.play_through(name)
    if sys.platform == "win32":
        from sidestep.backends import volume
        id_ = next(d["id"] for d in ma.Devices().get_captures() if audio.CABLE[1] in d["name"])
        volume.make_main(ma.ffi.string(ma.ffi.cast("wchar_t*", id_)))
        time.sleep(1)


def level(data):
    a = array.array("h", bytes(data))[::7]
    return math.sqrt(sum(v * v for v in a) / max(1, len(a)))


@pytest.fixture
def tone(tmp_path):
    if sys.platform == "win32":  # not as our child, because what those play is left out too
        script = tmp_path / "tone.py"
        script.write_text(TONE)
        run = "(Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine='\"%s\" \"%s\"'}).ProcessId" % (sys.executable, script)
        pid = subprocess.check_output(["powershell", "-Command", run], text=True).strip()
        time.sleep(3)
        yield
        subprocess.run(["taskkill", "/F", "/PID", pid], check=True)
        return
    p = subprocess.Popen([sys.executable, "-c", TONE], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "playing"
    yield
    p.kill()
    p.wait()


def record(what, keep, device="", seconds=1.5):
    heard = bytearray()
    capture = audio.Capture(what, keep, device, heard.extend)
    try:
        time.sleep(seconds)
    finally:
        capture.close()
    return heard


@pytest.mark.parametrize("keep", [True, False])
def test_hears_what_other_programs_play(tone, keep):
    heard = record("system", keep)
    print("keep", keep, "ms", len(heard) / MS, "level", level(heard[-500 * MS:]))
    assert len(heard) > 1000 * MS
    assert level(heard[-500 * MS:]) > 1000


@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutes the device itself")
def test_speakers_are_muted_and_given_back():
    from sidestep.backends import volume

    def muted():
        speakers = volume._Speakers()
        try:
            return speakers.muted
        finally:
            speakers.close()
    assert not muted()
    capture = audio.Capture("system", False, "", lambda data: None)
    assert not muted()  # the main output is the cable here, which carries the microphone
    capture.close()
    volume.mute()  # as if we crashed here
    assert muted()
    volume.unmute()
    assert not muted()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutes the device itself")
def test_muted_speakers_are_still_heard_elsewhere(tone):
    from sidestep.backends import volume
    volume.mute()
    try:
        assert level(record("system", True)[-500 * MS:]) > 1000
    finally:
        volume.unmute()


@pytest.mark.parametrize("left_out", [True, False])
def test_a_shared_microphone_does_not_come_back(left_out, monkeypatch):
    """The cable is the main output here, as it can be after installing it."""
    if not left_out:  # shows that it would come back otherwise
        if sys.platform != "win32":
            pytest.skip("the Mac always leaves us out")
        monkeypatch.setattr(audio.Capture, "_without_us", lambda *args: False)
    monkeypatch.setattr(audio, "_keep_private", lambda: None)
    loud = array.array("h", (int(9000 * math.sin(i * 0.06)) for i in range(480) for _ in "LR")).tobytes()
    player = audio.Player("mic")
    heard, came = bytearray(), bytearray()
    system = audio.Capture("system", True, "", heard.extend)
    cable = audio.Capture("mic", False, "", came.extend)
    try:
        start = time.monotonic()
        for i in range(150):
            player.push(loud)
            time.sleep(max(0, start + (i + 1) * 0.01 - time.monotonic()))
    finally:
        for device in (cable, system, player):
            device.close()
    print("in the cable", level(came[-500 * MS:]), "coming back", level(heard[-500 * MS:]))
    assert level(came[-500 * MS:]) > 500
    assert level(heard[-500 * MS:]) < 5 if left_out else level(heard[-500 * MS:]) > 500


def test_microphone_comes_out_of_the_cable_with_little_delay():
    heard, times = bytearray(), []

    def emit(data):
        heard.extend(data)
        times.append((time.monotonic(), len(heard)))
    devices = audio._library().Devices()
    print([d["name"] for d in devices.get_playbacks()], [d["name"] for d in devices.get_captures()])
    # By name, as when a microphone has been chosen.
    cable = next(d["name"] for d in devices.get_captures() if "BlackHole" in d["name"] or "CABLE" in d["name"])
    player = audio.Player("mic")
    capture = audio.Capture("mic", False, cable, emit)
    try:
        quiet = bytes(10 * MS)
        loud = array.array("h", (int(9000 * math.sin(i * 0.06)) for i in range(480) for _ in "LR")).tobytes()
        start = time.monotonic()
        began = None
        for i in range(250):
            if i == 100:
                began = time.monotonic()
            player.push(loud if i >= 100 else quiet)
            time.sleep(max(0, start + (i + 1) * 0.01 - time.monotonic()))
    finally:
        player.close()
        capture.close()
    assert level(heard[-300 * MS:]) > 500
    arrived = next(t for t, end in times if t > began and level(heard[max(0, end - 5 * MS):end]) > 1000)
    print(f"delay through player, cable and capture: {(arrived - began) * 1000:.0f} ms, waiting {player.buffer.waiting:.0f}")
    assert arrived - began < 0.25


def test_a_missing_microphone_is_named():
    print("microphones", audio.microphones())
    with pytest.raises(audio.SoundError, match="Old headset is not connected"):
        audio.Capture("mic", False, "Old headset", lambda data: None)


def test_callers_do_not_hear_what_the_computer_plays(tone):
    before = audio.outputs()
    print("outputs", before)
    assert before["leaks"]
    with pytest.raises(audio.SoundError):
        audio.play_through("Old speakers")
    if not before["others"]:
        pytest.skip("there is nothing else to play through")
    leaked = level(record("mic", False)[-500 * MS:])
    player = audio.Player("mic")  # sharing a microphone is all it takes
    try:
        time.sleep(1)
        now = level(record("mic", False)[-500 * MS:])
        still = level(record("system", True)[-500 * MS:])
    finally:
        player.close()
    print("in the microphone before", leaked, "and after", now, "still heard by Listen", still)
    assert leaked > 1000 and now < 5 and still > 1000
    assert not audio.outputs()["leaks"]


@pytest.mark.parametrize("case", ["running", "started after"])
def test_diag(case, request, monkeypatch):
    other = audio.outputs()["others"][0]
    if case == "running":
        request.getfixturevalue("tone")
        audio.play_through(other); time.sleep(1)
    else:
        audio.play_through(other); time.sleep(1)
        request.getfixturevalue("tone")
    a = level(record("system", True)[-500 * MS:])
    monkeypatch.setattr(audio.Capture, "_without_us", lambda *args: False)
    b = level(record("system", True)[-500 * MS:])
    ma = audio._library(); id_ = [d["name"] for d in ma.Devices().get_captures()]
    c = level(record("mic", False, "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)")[-500 * MS:])
    print("in the microphone DIAG", case, "process loopback", a, "plain loopback", b, "hifi capture", c)
