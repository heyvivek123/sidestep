"""Measures the memory and processor time that two connected copies use.

Usage: python packaging/usage.py <program> [arguments of the program...]
"""

import ctypes
import faulthandler
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil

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
SECONDS = 12
faulthandler.dump_traceback_later(200, exit=True)
root = Path(tempfile.mkdtemp())
SOUND = bool(os.environ.get("SIDESTEP_SOUND_TEST"))


def call(url, path, **args):
    data = json.dumps(args).encode() if path != "state" else None
    return json.load(urllib.request.urlopen(urllib.request.Request(url + path, data=data), timeout=30))


def webkit():
    return [p for p in psutil.process_iter(["name"]) if "com.apple.WebKit" in (p.info["name"] or "")]


def spent(p):
    """Processor time in seconds. Windows' usual figure misses short bursts, so count cycles."""
    if sys.platform != "win32":
        return float(sum(p.cpu_times()[:2]))
    handle = kernel32.OpenProcess(0x1000, False, p.pid)
    cycles = ctypes.c_ulonglong()
    kernel32.QueryProcessCycleTime(handle, ctypes.byref(cycles))
    kernel32.CloseHandle(handle)
    return cycles.value / CYCLES


if sys.platform == "win32":
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.QueryProcessCycleTime.argtypes = ctypes.c_void_p, ctypes.c_void_p
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    CYCLES, start = 1, time.perf_counter()
    first = spent(psutil.Process())
    while time.perf_counter() - start < 1:
        pass
    CYCLES = spent(psutil.Process()) - first


def memory(p):
    if sys.platform == "darwin":
        text = subprocess.run(["sudo", "-n", "footprint", "-f", "bytes", str(p.pid)],
                              capture_output=True, text=True, timeout=20).stdout
        found = re.search(r"Footprint: (\d+)", text)
        return int(found[1]) if found else 0
    return p.memory_full_info().uss


def cost(processes, measure):
    total = 0
    for p in processes:
        try:
            total += measure(p)
        except (psutil.Error, OSError):
            pass
    return total


def measure(label, copies):
    groups = {name: [p := psutil.Process(process.pid), *p.children(recursive=True)] for name, process in copies.items()}
    pages = {name: group[1:] for name, group in groups.items()}
    own = {name: group[:1] for name, group in groups.items()}
    if sys.platform == "darwin":
        pages = {"both": webkit()}
    parts = {**{f"{n} itself": g for n, g in own.items()}, **{f"{n} page": g for n, g in pages.items()}}
    before = {k: cost(g, spent) for k, g in parts.items()}
    time.sleep(SECONDS)
    for k, g in parts.items():
        cpu, size = cost(g, spent), cost(g, memory) / 1e6
        print(f"USAGE {label:22} {k:13} {len(g):2} processes {size:7.1f} MB {100 * (cpu - before[k]) / SECONDS:6.2f} % of a core",
              flush=True)


def pair(label, port, *args):
    copies, urls = {}, {}
    for name in ("host", "guest"):
        home = root / (label + name)
        home.mkdir()
        (home / "config.json").write_text(json.dumps({"port": port, "name": name}))
        copies[name] = subprocess.Popen([*sys.argv[1:], *args], env={**os.environ, "SIDESTEP_HOME": str(home)})
        for _ in range(300):
            if (home / "address").exists():
                break
            time.sleep(0.1)
        time.sleep(0.2)
        urls[name] = (home / "address").read_text()
    try:
        for name in copies:
            call(urls[name], "do/set_role", role=name)
        call(urls["host"], "do/start_pairing")
        call(urls["guest"], "do/pair", address="127.0.0.1", code=call(urls["host"], "state")["code"])
        time.sleep(16 if "--hidden" in args else 6)
        measure(label, copies)
        if "--hidden" not in args:
            for url in urls.values():
                try:
                    call(url, "hide")
                except OSError:
                    print("USAGE cannot close the window yet")
                    break
            else:
                time.sleep(12)
                measure(label + ", then closed", copies)
                for url in urls.values():
                    call(url, "show")
                time.sleep(5)
                measure("opened again", copies)
                if os.environ.get("SCREENSHOT"):
                    subprocess.run(json.loads(os.environ["SCREENSHOT"]), check=False)
        elif SOUND:
            call(urls["host"], "do/set_sound", name="sound", changes={"on": True, "keep": True})
            time.sleep(4)
            tone = subprocess.Popen([sys.executable, "-c", TONE])
            print("USAGE sound is", call(urls["host"], "state")["sound"]["sound"]["status"])
            measure("sound playing", copies)
            tone.kill()
    finally:
        for name, process in copies.items():
            home = root / (label + name)
            subprocess.run([*sys.argv[1:], "--quit"], env={**os.environ, "SIDESTEP_HOME": str(home)}, timeout=30)
            log = home / "sidestep.log"
            if log.exists():
                print(log.read_text("utf-8"))


from sidestep import audio
start = spent(psutil.Process())
for _ in range(10):
    audio.microphones()
print(f"USAGE one look for microphones: {100 * (spent(psutil.Process()) - start):.1f} ms")
if os.environ["MODE"] == "open":
    pair("window open", 25910)
else:
    pair("started hidden", 25920, "--hidden")
