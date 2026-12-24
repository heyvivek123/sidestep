"""Temporary: what the encoders of a Mac make of a limit."""
import random
import sys
import time

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="for macOS")
@pytest.mark.parametrize("codec", ["h264", "hevc"])
@pytest.mark.parametrize("step", [14, 28, 56, 112])
def test_measure(codec, step):
    import Quartz
    from PIL import Image, ImageDraw
    from sidestep.backends.macvideo import Encoder
    size, rnd, made = (1920, 1080), random.Random(2), []
    for n in range(12):
        image = Image.new("RGB", size, "#ECEEF0")
        draw = ImageDraw.Draw(image)
        for y in range(0, 1080, step):
            draw.text((rnd.randrange(60), y), "".join(rnd.choice("abcdefghijk lmnopqrstuvwxyz ") for _ in range(300)), fill="#7a818c")
        _, buffer = Quartz.CVPixelBufferCreate(None, *size, int.from_bytes(b"BGRA", "big"), None, None)
        data = Quartz.CFDataCreate(None, image.convert("RGBA").tobytes(), 1920 * 1080 * 4)
        Quartz.CIContext.context().render_toCVPixelBuffer_(Quartz.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
            data, 1920 * 4, Quartz.CGSizeMake(*size), Quartz.kCIFormatRGBA8, Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)), buffer)
        made.append(buffer)
    encoder, n = Encoder(size, codec), 0
    try:
        for bits in (encoder.bits, 3_000_000, 1_000_000, encoder.bits):
            encoder.limit(bits)
            rates = []
            for _ in range(5):
                total, begun = 0, time.monotonic()
                for i in range(24):
                    total += sum(len(p.data) for p in encoder.add(made[n % 12]))
                    n += 1
                    time.sleep(max(0, begun + (i + 1) / 60 - time.monotonic()))
                rates.append(round(total * 8 / (time.monotonic() - begun) / 1e6, 1))
            print(f"MEASURE {codec} every {step}: {bits / 1e6:.1f} asked, made {rates}")
    finally:
        encoder.close()
