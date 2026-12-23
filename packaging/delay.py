"""Bench: python packaging/delay.py cursor|sound"""
import array, asyncio, ctypes, math, os, statistics, subprocess, sys, tempfile, threading, time, json
from pathlib import Path
if sys.platform == "win32":
    ctypes.WinDLL("winmm").timeBeginPeriod(1)
clock = time.perf_counter
DIR = Path(os.environ.get("BENCH_DIR") or tempfile.mkdtemp())


class Base:
    os_name, autorepeats = "bench", True
    def screen(self): return (0, 0, 4000, 1000)
    def cursor(self): return (2000, 500)
    def warp(self, x, y): pass
    def ungrab(self): pass
    def still_grabbed(self): return True
    def buttons_down(self): return False
    def grab(self, emit): self.emit = emit; return True
    def problem(self): return None
    def clipboard_token(self): return 0
    def get_clipboard(self): return None
    def get_image(self): return None
    def clipboard_is_secret(self): return False


def make(role):
    from sidestep.config import Config
    from sidestep.engine import Engine
    d = DIR / role; d.mkdir()
    config = Config(d); config.data.update(role=role, port=25950, name=role)
    backend = Base()
    if role == "guest":
        from sidestep import backends
        real = backends.load()
        backend = real
        moves = backend.arrived = []
        move, screen = real.move, real.screen
        if os.environ.get("FAKE_POST"): move = lambda x, y: None
        real.screen = lambda: (screen(), (0, 0, 4000, 1000))[1]  # still pays for asking
        def timed(x, y):
            move(x, y); moves.append((clock(), x, y))
        real.move = timed
    e = Engine(config, backend); e.start()
    return e, backend


def guest():
    e, b = make("guest")
    code = sys.stdin.readline().strip()
    e.do("pair", {"address": "127.0.0.1", "code": code})
    print("ok", flush=True)
    sys.stdin.readline()
    print(json.dumps(b.arrived), flush=True)
    os._exit(0)


def cursor():
    e, b = make("host")
    p = subprocess.Popen([sys.executable, __file__, "guest"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env={**os.environ, "BENCH_DIR": str(DIR), "PYTHONPATH": "."})
    e.do("start_pairing", {})
    p.stdin.write(e.do("state", {})["code"] + "\n"); p.stdin.flush()
    while p.stdout.readline().strip() != "ok": pass
    while not e.role.links: time.sleep(.05)
    time.sleep(1)
    results, lines = [], []
    for rate in (125, 1000):
        link = next(iter(e.role.links))
        e.do("switch", {"id": link}); time.sleep(.3)
        y = 500; sent = []
        b.emit("motion", -1900, 0 if rate == 125 else 100)
        time.sleep(.1)
        n, start = 6 * rate, clock()
        if n > 3800: n = 3800
        for i in range(n):
            while clock() < start + i / rate:
                time.sleep(0.0003)
            sent.append(clock()); b.emit("motion", 1, 0)
        time.sleep(.3)
        lines.append((rate, sent, 500 if rate == 125 else 600))
        e.do("switch", {"id": None}); time.sleep(.2)
    p.stdin.write("\n"); p.stdin.flush()
    got = json.loads(p.stdout.readline())
    for rate, sent, y in lines:
        came = [(t, x - 100) for t, x, yy in got if yy == y and x > 100 and t > sent[0]]
        delays, k = [], 0
        for i, t in enumerate(sent, 1):
            while k < len(came) and came[k][1] < i: k += 1
            if k < len(came): delays.append((came[k][0] - t) * 1000)
        delays.sort()
        q = lambda f: delays[int(f * (len(delays) - 1))]
        print(f"DELAY cursor {rate:4} Hz: moves {len(came)} of {len(sent)}, median {q(.5):.2f} p95 {q(.95):.2f} p99 {q(.99):.2f} max {q(1):.2f} ms", flush=True)
    os._exit(0)


def level(d):
    s = array.array("h", bytes(d)[:len(d) // 2 * 2]); return max(map(abs, s), default=0)


def sound():
    from sidestep import audio
    ma = audio._library(); MS = audio.MS; lib = ma.lib
    def quick(kind, fixed, auto):
        class Q(kind):
            def _make_context(self, *a):
                self._devconfig.noFixedSizedCallback = fixed
                self._devconfig.wasapi.noAutoConvertSRC = auto
                return super()._make_context(*a)
        return Q
    name = "BlackHole" if sys.platform == "darwin" else "CABLE Output"
    source = next(d["id"] for d in ma.Devices().get_captures() if name in d["name"])
    def trial(label, least, play, take):
        buffer = audio.Buffer(); buffer.LEAST = least; buffer._reserve = least
        def feed():
            n = yield b""
            while True: n = yield buffer.pull(n * 4)
        heard = []
        def drain():
            while True:
                d = yield
                heard.append((clock(), max(map(abs, d))))
        out = quick(ma.PlaybackDevice, *play[2:])(ma.SampleFormat.SIGNED16, 2, 48000, play[0], audio._cable(ma), play[1])
        cap = quick(ma.CaptureDevice, *take[2:])(ma.SampleFormat.SIGNED16, 2, 48000, take[0], source, take[1])
        out.start(audio._started(feed())); cap.start(audio._started(drain()))
        quiet = array.array("h", (40 for _ in range(960))).tobytes()
        loud = array.array("h", (9000 for _ in range(960))).tobytes()
        start, clicks, dry, was = clock(), [], 0, None
        for i in range(450):
            while clock() < start + i * .01: time.sleep(.0005)
            hit = i > 120 and i % 23 == 0
            if hit: clicks.append(clock())
            buffer.push(loud if hit else quiet)
            if i > 100 and buffer._ran_dry and buffer._ran_dry != was: dry += 1; was = buffer._ran_dry
        time.sleep(.2); out.close(); cap.close()
        d = []
        for c in clicks:
            t = next((t for t, l in heard if t > c and l > 4000), None)
            if t and t - c < .22: d.append((t - c) * 1000)
        print(f"DELAY sound {label:34} mean {statistics.mean(d) if d else 0:6.1f} worst {max(d, default=0):6.1f} ms, clicks {len(d)}/{len(clicks)}, ran dry {dry}, reserve {buffer._reserve:.0f}, out {out._device.playback.internalPeriodSizeInFrames}x{out._device.playback.internalPeriods} @{out._device.playback.internalSampleRate} in {cap._device.capture.internalPeriodSizeInFrames}x{cap._device.capture.internalPeriods}", flush=True)
    now = (10, 0, 0, 0)
    for label, *v in [
        ("as now", 15, now, now), ("reserve 5", 5, now, now),
        ("5, no fixed", 5, (10, 0, 1, 0), (10, 0, 1, 0)),
        ("5, play 10x2", 5, (10, 2, 1, 0), (10, 0, 1, 0)),
        ("5, play 5x2", 5, (5, 2, 1, 0), (10, 0, 1, 0)),
        ("5, play 5x2, take 5", 5, (5, 2, 1, 0), (5, 0, 1, 0)),
        ("5, play 5x2, take 5, native", 5, (5, 2, 1, 1), (5, 0, 1, 1)),
        ("5, play 3x2, take 3, native", 5, (3, 2, 1, 1), (3, 0, 1, 1)),
        ("5, play 10x2, take 10, native", 5, (10, 2, 1, 1), (10, 0, 1, 1)),
        ("as now again", 15, now, now)]:
        try: trial(label, *v)
        except Exception as e: print("DELAY sound", label, repr(e), flush=True)


{"cursor": cursor, "guest": guest, "sound": sound}[sys.argv[1]]()
