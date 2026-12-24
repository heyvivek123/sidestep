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
