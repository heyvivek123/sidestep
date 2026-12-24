"""Video of a screen: what is known of its formats everywhere, and on Windows the encoder itself."""

import ctypes
import json
import struct
import subprocess
import sys
import time

import pytest

from sidestep import video

# The sequence and picture parameter sets of 1920 x 1080 as x264 writes them, and the start of a key picture.
SPS = bytes.fromhex("6764002aacb200f0044fcb08000003000800000303c478c19240")
PPS = bytes.fromhex("68ebc3cb22c0")
KEY = b"".join(b"\0\0\0\1" + part for part in (SPS, PPS, b"\x65\x88\x84\x01"))
LATER = b"\0\0\0\1\x41\x9a\x02\x03"


def test_h264_says_that_no_picture_is_held_back():
    assert video.is_key(KEY, "h264") and not video.is_key(LATER, "h264")
    assert video.headers(KEY, "h264") == b"\0\0\0\1" + SPS + b"\0\0\0\1" + PPS
    assert video.headers(LATER, "h264") == b""
    changed = video.no_waiting(KEY)
    assert changed != KEY and changed.endswith(KEY[KEY.index(PPS):])
    assert video.no_waiting(changed) == changed
    r = video._Bits(changed[changed.index(b"\x67") + 1:].replace(b"\0\0\3", b"\0\0"))
    assert (r.u(8), r.u(16) >= 0, r.ue(), r.ue(), r.ue(), r.ue(), r.u(2), r.ue()) == (100, True, 0, 1, 0, 0, 0, 0)
    assert video.no_waiting(b"\0\0\0\1\x67\x64") == b"\0\0\0\1\x67\x64"  # nonsense stays as it is


def test_video_as_macs_make_it():
    parts = [SPS, PPS]
    box = bytes([1, 100, 0, 40, 255, 0xE1]) + len(SPS).to_bytes(2, "big") + SPS + b"\1" + len(PPS).to_bytes(2, "big") + PPS + b"\xfd\xf8\xf8\0"
    assert video.headers_of_mp4(box, "h264") == b"".join(b"\0\0\0\1" + part for part in parts)
    parts = [b"\x40\1vps", b"\x42\1sequence", b"\x44\1pps"]
    box = bytes(22) + b"\3" + b"".join(bytes([0x80 | part[0] >> 1, 0, 1, 0, len(part)]) + part for part in parts)
    sent = video.headers_of_mp4(box, "hevc")
    assert sent == b"".join(b"\0\0\0\1" + part for part in parts) == video.headers(sent, "hevc")
    assert video.from_mp4(b"\0\0\0\2ab\0\0\0\1c") == b"\0\0\0\1ab\0\0\0\1c"


def test_only_known_formats():
    assert video.codecs(["h264", "vp8", "hevc"]) == ("hevc", "h264")
    assert video.codecs(None) == video.codecs("h264") == video.codecs([3]) == ()


def test_a_busy_screen_fits_the_way_there():
    """Everything changes all the time for five seconds, over ways of different speed."""
    from sidestep.screens import AHEAD, LEAST, _Way
    full = video.bitrate(2560, 1600)

    def film(megabits):
        now, arrives, trips, free, due, before = 0.0, [], [], 0.0, 0.0, 0.0
        way = _Way(lambda: now)
        while now < 12:
            while arrives and arrives[0] <= now:
                arrives.pop(0)
                way.seen()
                trips.append((now, way.trip))
            if now >= due and way._room.is_set():
                size = int(way.bits / 8 * 1.4 * min(.1, now - before)) if 4 < now < 9 and way.bits else 8000
                way.add(AHEAD, size, full)
                free = max(free, now) + size * 8 / megabits / 1e6
                arrives.append(free + .012)
                before, due = now, max(due + 1 / 60, now - 1 / 60)
            now += .0005
            assert way.bits is None or LEAST <= way.bits <= full
        busy = sorted(trip for at, trip in trips if 4.5 < at < 9)
        return len(busy) / 4.5, busy[len(busy) * 9 // 10], way.bits

    for megabits in (15, 25, 40, 60):
        rate, late, _ = film(megabits)
        assert rate > 40 and late < 70, (megabits, rate, late)
    assert film(15)[2] < 12_000_000  # what the way can take is remembered while the screen is still
    assert film(200)[2] == full  # and one that takes everything is left alone


def test_pictures_wait_for_the_ones_before():
    from sidestep.screens import _Way
    way = _Way()
    way.add(1, 50_000)  # not video
    assert not way._room.is_set() and way.bits is None
    way.seen()
    assert way._room.is_set() and way.trip is not None and way.bits is None
    way.seen()  # one too many
    way.add(4, 1000, 20_000_000)
    assert way._room.is_set() and way.bits == 20_000_000
    way.add(4, 900_000, 20_000_000)  # a large one goes, and then nothing until it is there
    assert not way._room.is_set()
    way.seen(), way.seen()
    assert way._room.is_set()


@pytest.fixture
def moving():
    """A window in which something moves all the time."""
    window = subprocess.Popen([sys.executable, "-c", """
import tkinter
root = tkinter.Tk(); root.geometry("700x500+40+40"); root.attributes("-topmost", True)
box = tkinter.Text(root, font=("Arial", 13)); box.pack(fill="both", expand=True)
box.insert("end", "\\n".join(f"{i} The quick brown fox jumps over the lazy dog" for i in range(3000)))
at = [0]
def go():
    at[0] += 1; box.yview_scroll(3, "pixels"); root.after(8, go)
go(); root.mainloop()"""])
    time.sleep(2)
    yield
    window.terminate()


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="for Windows and macOS")
@pytest.mark.parametrize("formats", [video.CODECS, ("h264",)])
def test_the_screen_as_video(moving, formats, capsys):
    if sys.platform == "win32":
        from sidestep.backends.winscreen import Camera
    else:
        import Quartz
        from sidestep.backends.macscreen import Camera
        if not Quartz.CGPreflightScreenCaptureAccess():
            pytest.skip("may not look at the screen here")
    camera, packets, at, asked = Camera(1920, None, formats), [], [], None
    try:
        end = time.monotonic() + 6
        while time.monotonic() < end:
            got = camera.take(.5)
            assert got is None or isinstance(got, list), "pictures instead of video"
            packets += got or []
            at += [time.monotonic()] * len(got or [])
            if len(packets) >= 40 and asked is None:
                camera.key, asked = True, len(packets)
    finally:
        camera.close()
    said = capsys.readouterr().out
    print(said)
    for setting in ("AllowFrameReordering", "AverageBitRate", "MaxKeyFrameInterval "):  # what the video cannot do without
        assert setting + (" " if setting[-1] != " " else "") + "is not possible" not in said
    keys = [i for i, p in enumerate(packets) if p.key]
    size = sum(len(p.data) for p in packets)
    took = sorted(p.took for p in packets)
    print(f"{packets[0].width} x {packets[0].height} by {packets[0].how}: {len(packets) / (at[-1] - at[0]):.0f} a second, "
          f"{took[len(took) // 2] * 1000:.1f} ms each, {took[-3] * 1000:.0f} at worst, {size * 8 / (at[-1] - at[0]) / 1e6:.1f} Mbit/s, keys at {keys}")
    assert keys[0] == 0 and any(asked <= k < asked + 10 for k in keys), "no picture that stands by itself when asked"
    assert len(packets) > 60
    with open("video.bin", "wb") as f:  # for a Mac to play
        for p in packets:
            about = json.dumps(p.about()).encode()
            f.write(struct.pack(">II", len(about), len(p.data)) + about + p.data)
    av = pytest.importorskip("av")
    decoder, pictures = av.CodecContext.create(packets[0].codec, "r"), []
    for i, p in enumerate(packets):
        now = decoder.decode(av.Packet(p.data))
        assert len(now) == 1, f"picture {i} was held back"
        pictures += now
    from PIL import ImageGrab
    pictures[-1].to_image().save("video.png")
    ImageGrab.grab().save("screen.png")


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="for Windows and macOS")
@pytest.mark.parametrize("codec", ["h264", "hevc"])
def test_an_encoder_makes_do_with_less(codec):
    """A screen that is entirely new in each picture, first with the usual bits and then with a few."""
    import random
    from PIL import Image, ImageDraw
    size, pictures, rnd = (1920, 1080), [], random.Random(2)
    for n in range(12):
        image = Image.new("RGB", size, rnd.choice(["#ECEEF0", "#15171c", "#ffffff"]))
        draw = ImageDraw.Draw(image)
        for y in range(0, 1080, 14):
            draw.text((rnd.randrange(60), y), "".join(rnd.choice("abcdefghijk lmnopqrstuvwxyz ") for _ in range(300)), fill="#7a818c")
        pictures.append(image)
    if sys.platform == "win32":
        from sidestep.backends.com import Failed
        from sidestep.backends.winvideo import Encoder
        raw = [ctypes.create_string_buffer(i.convert("RGBX").tobytes("raw", "BGRX"), 1920 * 1080 * 4) for i in pictures]
        try:
            encoder = Encoder(size, size[0], codec, False)
        except Failed as e:
            pytest.skip(str(e))
        add = lambda n: encoder.add(ctypes.addressof(raw[n % 12]), 1920 * 4)
    else:
        import Quartz
        from sidestep.backends.macvideo import Encoder
        made = []
        for image in pictures:
            _, buffer = Quartz.CVPixelBufferCreate(None, *size, int.from_bytes(b"BGRA", "big"), None, None)
            data = Quartz.CFDataCreate(None, image.convert("RGBA").tobytes(), 1920 * 1080 * 4)
            Quartz.CIContext.context().render_toCVPixelBuffer_(Quartz.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
                data, 1920 * 4, Quartz.CGSizeMake(*size), Quartz.kCIFormatRGBA8, Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)), buffer)
            made.append(buffer)
        try:
            encoder = Encoder(size, codec)
        except OSError as e:
            pytest.skip(str(e))
        add = lambda n: encoder.add(made[n % 12])

    def film(first):
        sizes, begun = [], time.monotonic()
        for n in range(first, first + 120):
            sizes += [len(p.data) for p in add(n)]
            time.sleep(max(0, begun + (n - first + 1) / 60 - time.monotonic()))
        sizes, took = sizes[len(sizes) // 3:], time.monotonic() - begun
        return sum(sizes) * 8 / (took * 2 / 3) / 1e6, max(sizes) / 1000, len(sizes) * 1.5 / took
    try:
        usual, few, back = encoder.bits, 3_000_000, None
        before = film(0)
        encoder.limit(few)
        after = film(120)
        encoder.limit(usual)
        back = film(240)
    finally:
        encoder.close()
    for name, bits, (rate, most, count) in (("usual", usual, before), ("few", few, after), ("usual again", usual, back)):
        print(f"{codec} by {encoder.how}, {name}: {bits / 1e6:.1f} asked, {rate:.1f} Mbit/s made, {most:.0f} KB at most, {count:.0f} a second")
    assert after[0] < before[0] * .6 and back[0] > after[0] * 1.5
    assert after[2] > 15, "pictures were left out"


@pytest.mark.skipif(sys.platform != "win32", reason="for Windows")
@pytest.mark.parametrize("source, width", [((1920, 1080), 1920), ((2560, 1440), 2560), ((1366, 768), 1366)])
def test_sizes_and_speed_of_the_encoder(source, width):
    from PIL import Image, ImageDraw
    from sidestep.backends.winvideo import Encoder
    image = Image.new("RGB", (source[0], source[1] + 400), "#ECEEF0")
    draw = ImageDraw.Draw(image)
    for y in range(0, image.height, 16):
        draw.text((20, y), f"{y} The quick brown fox jumps over the lazy dog. " * 6, fill="#111215")
    draw.rectangle((100, 100, 500, 400), fill="#c01020")
    draw.rectangle((600, 0, 900, image.height), fill="#ECEEF0")
    raw = image.convert("RGBX").tobytes("raw", "BGRX")
    encoder, packets, times = Encoder(source, width, "h264", False), [], []
    converting, work = [], encoder.convert.work

    def timed(sample):
        begun = time.perf_counter()
        made = work(sample)
        converting.append(time.perf_counter() - begun)
        return made
    encoder.convert.work = timed
    try:
        for i in range(60):
            begun = time.perf_counter()
            line = source[0] * 4
            memory = ctypes.create_string_buffer(raw[i * line:i * line + line * source[1]], line * source[1])
            begun = time.perf_counter()
            packets += encoder.add(ctypes.addressof(memory), line)
            times.append(time.perf_counter() - begun)
    finally:
        encoder.close()
    print(f"{source} at {width} by {encoder.how}: {sorted(times)[30] * 1000:.1f} ms each, of that {sorted(converting)[30] * 1000:.1f} to convert, {sum(len(p.data) for p in packets[1:]) / 59 / 1024:.1f} KB")
    assert len(packets) == 60 and packets[0].key
    av = pytest.importorskip("av")
    decoder = av.CodecContext.create("h264", "r")
    shown = [f for p in packets for f in decoder.decode(av.Packet(p.data))]
    assert len(shown) == 60 and (shown[0].width, shown[0].height) == encoder.size
    k = encoder.size[0] / source[0]
    red, ground = shown[0].to_image().getpixel((int(300 * k), int(250 * k))), shown[0].to_image().getpixel((int(750 * k), int(250 * k)))
    print(red, ground, shown[0].colorspace)
    assert all(abs(a - b) < 12 for a, b in zip(red, (0xc0, 0x10, 0x20))) and all(abs(a - b) < 8 for a, b in zip(ground, (0xec, 0xee, 0xf0)))


@pytest.mark.skipif(sys.platform != "win32", reason="for Windows")
def test_what_the_encoder_listens_to(monkeypatch):
    """To find out, for now."""
    import random
    from PIL import Image, ImageDraw
    from sidestep.backends import winvideo as v
    size, rnd = (1920, 1080), random.Random(2)

    def buffers(hard):
        made = []
        tall = Image.new("RGB", (1920, 1080 * 3), "#ECEEF0")
        d = ImageDraw.Draw(tall)
        for y in range(0, tall.height, 16):
            d.text((20, y), f"{y} The quick brown fox jumps over the lazy dog. " * 6, fill="#111215")
        for x in range(0, 1920, 8):
            d.rectangle((x, 400, x + 8, 700), fill=(x % 255, x * 7 % 255, 90))
        for n in range(12):
            at = rnd.randrange(0, 2100) if hard else n * 24
            made.append(ctypes.create_string_buffer(tall.crop((0, at, 1920, at + 1080)).convert("RGBX").tobytes("raw", "BGRX"), 1920 * 1080 * 4))
        return made
    usual_set = v.Encoder._set
    codes = {}
    names = {v.MEAN: "mean", v.MOST: "most", v.BUFFER: "buffer", v.RATE_CONTROL: "control", v.LOW_LATENCY: "latency", v.BETWEEN: "between", v.KEY_EVERY: "keys", v.KEY_NOW: "now"}
    for hard in (True, False):
        raw = buffers(hard)
        for control, buffer, start, later in ((1, True, None, 3e6), (1, False, None, 3e6), (1, True, 3e6, 3e6), (0, True, None, 3e6), (0, False, None, 3e6), (0, True, 3e6, 3e6), (2, False, None, 3e6)):
            def setting(self, key, value):
                if key == v.BUFFER and not buffer:
                    return 0
                if key == v.RATE_CONTROL:
                    value = control
                code = usual_set(self, key, value)
                codes[names.get(key)] = hex(code & 0xFFFFFFFF)
                return code
            monkeypatch.setattr(v.Encoder, "_set", setting)
            monkeypatch.setattr(v, "bitrate", lambda *_: int(start or 11.2e6))
            codes.clear()
            e = v.Encoder(size, 1920, "h264", False)
            first, out = dict(codes), []
            codes.clear()
            try:
                for part in range(2):
                    if part:
                        e.limit(int(later))
                    sizes, begun = [], time.monotonic()
                    for n in range(75):
                        sizes += [len(p.data) for p in e.add(ctypes.addressof(raw[n % 12]), 1920 * 4)]
                        time.sleep(max(0, begun + (n + 1) / 30 - time.monotonic()))
                    out.append(f"{sum(sizes[25:]) * 8 / (time.monotonic() - begun) * 1.5 / 1e6:.1f} Mbit/s, {max(sizes[25:]) / 1000:.0f} KB at most")
            finally:
                e.close()
            print(f"asked, hard={hard} control={control} buffer={buffer} start={start}: {out} {first} later {codes}")
