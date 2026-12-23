"""Measures the memory and processor time that two connected copies use.

Usage: python packaging/usage.py <program> [arguments of the program...]
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil

SECONDS = 12
root = Path(tempfile.mkdtemp())
SOUND = bool(os.environ.get("SIDESTEP_SOUND_TEST"))


def call(url, path, **args):
    data = json.dumps(args).encode() if path != "state" else None
    return json.load(urllib.request.urlopen(urllib.request.Request(url + path, data=data), timeout=30))


def webkit():
    found = []
    for p in psutil.process_iter(["name"]):
        if "com.apple.WebKit" in (p.info["name"] or ""):
            found.append(p)
    return found


def cost(processes):
    memory = cpu = 0
    for p in processes:
        try:
            memory += p.memory_full_info().uss
            cpu += sum(p.cpu_times()[:2])
        except psutil.Error:
            pass
    return memory / 1e6, cpu


def measure(label, copies):
    groups = {name: [p := psutil.Process(process.pid), *p.children(recursive=True)] for name, process in copies.items()}
    pages = {name: group[1:] for name, group in groups.items()}
    own = {name: group[:1] for name, group in groups.items()}
    if sys.platform == "darwin":
        pages = {"both": webkit()}
    parts = {**{f"{n} itself": g for n, g in own.items()}, **{f"{n} page": g for n, g in pages.items()}}
    before = {k: cost(g)[1] for k, g in parts.items()}
    time.sleep(SECONDS)
    for k, g in parts.items():
        memory, cpu = cost(g)
        print(f"USAGE {label:22} {k:13} {len(g):2} processes {memory:7.1f} MB {100 * (cpu - before[k]) / SECONDS:6.2f} % of a core",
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
        time.sleep(6)
        measure(label, copies)
        if "--hidden" not in args:
            for url in urls.values():
                try:
                    call(url, "hide")
                except OSError:
                    print("USAGE cannot close the window yet")
                    break
            else:
                time.sleep(8)
                measure(label + ", then closed", copies)
        elif SOUND:
            call(urls["host"], "do/set_sound", name="sound", changes={"on": True, "keep": True})
            time.sleep(4)
            print("USAGE sound is", call(urls["host"], "state")["sound"]["sound"]["status"])
            measure("sound playing", copies)
    finally:
        for name, process in copies.items():
            home = root / (label + name)
            subprocess.run([*sys.argv[1:], "--quit"], env={**os.environ, "SIDESTEP_HOME": str(home)}, timeout=30)
            log = home / "sidestep.log"
            if log.exists():
                print(log.read_text("utf-8"))


pair("window open", 25910)
pair("started hidden", 25920, "--hidden")
