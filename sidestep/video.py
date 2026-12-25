"""What is known of video here: a screen as H.264 or H.265, which is many times smaller than pictures of it."""

import re
from dataclasses import dataclass

CODECS = "hevc", "h264"  # the smallest first
RATE = 60  # pictures a second, at most
REPEATS = 14  # of the last picture once nothing moves, to make it sharp
SETTLED = 2  # so many of them, and the screen is still


@dataclass
class Packet:
    """One picture of a video. All but key ones only say what changed since the one before."""
    data: bytes
    codec: str
    key: bool
    width: int
    height: int
    took: float = 0.0  # seconds from the screen to here
    how: str = ""  # what made it

    def about(self):
        return {"codec": self.codec, "key": self.key, "width": self.width, "height": self.height,
                "took": round(self.took * 1000, 1), "how": self.how}


def codecs(asked):
    """Those of the asked ones that are known here."""
    return tuple(c for c in CODECS if isinstance(asked, (list, tuple)) and c in asked)


def bitrate(width, height):
    """Bits a second that keep small text sharp while all of it moves. Screens mostly need far fewer."""
    return min(40_000_000, max(3_000_000, int(width * height * RATE * .09)))


def allowed(bits, size, again):
    """The bits a second for the next picture, or None for the usual ones. again: how many repeats are left after it.

    What moves makes do with what the way there can take. A still screen has all the time it needs, so it gets
    everything: with few bits, small text would stay blurred until something else moves.
    """
    return bitrate(*size) if bits and again <= REPEATS - SETTLED else bits


def units(data):
    """The parts of a picture, as (start, end, kind) of each. The start code before a part is not in it."""
    starts = [m.end() for m in re.finditer(b"\0\0\1", data)]
    for start, after in zip(starts, [*starts[1:], None]):
        end = len(data) if after is None else after - 3
        while end > start and data[end - 1] == 0:
            end -= 1
        if end > start:
            yield start, end, data[start]


def headers(data, codec):
    """What a decoder needs before the first picture, or b"" where it is not in here."""
    wanted = (7, 8) if codec == "h264" else (32, 33, 34)
    found = [b"\0\0\0\1" + data[a:b] for a, b, kind in units(data) if _kind(kind, codec) in wanted]
    return b"".join(found) if len(found) >= len(wanted) else b""


def is_key(data, codec):
    kinds = (5,) if codec == "h264" else (16, 17, 18, 19, 20, 21)
    return any(_kind(kind, codec) in kinds for _, _, kind in units(data))


def _kind(first, codec):
    return first & 31 if codec == "h264" else first >> 1 & 63


def from_mp4(data):
    """A picture as Macs make it, where each part has its length before it, as it is sent."""
    out, at = [], 0
    while at + 4 <= len(data):
        size = int.from_bytes(data[at:at + 4], "big")
        out.append(b"\0\0\0\1" + data[at + 4:at + 4 + size])
        at += 4 + size
    return b"".join(out)


def headers_of_mp4(box, codec):
    """What a decoder needs first, out of an avcC or hvcC box."""
    out, at = [], 5 if codec == "h264" else 22

    def take(count):
        nonlocal at
        for _ in range(count):
            size = int.from_bytes(box[at:at + 2], "big")
            out.append(b"\0\0\0\1" + box[at + 2:at + 2 + size])
            at += 2 + size

    if codec == "h264":
        for mask in (31, 255):
            count, at = box[at] & mask, at + 1
            take(count)
    else:
        kinds, at = box[at], at + 1
        for _ in range(kinds):
            count, at = int.from_bytes(box[at + 1:at + 3], "big"), at + 3
            take(count)
    return b"".join(out)


def no_waiting(data):
    """Say in H.264 that its pictures come in the order they are shown.

    Encoders leave that out. Players then hold several back, which Safari does, in case an earlier one follows.
    """
    for start, end, kind in units(data):
        if kind & 31 == 7:
            try:
                return data[:start] + _rewrite(data[start:end]) + data[end:]
            except (IndexError, ValueError):
                return data
    return data


class _Bits:
    def __init__(self, data):
        self.bits, self.at = "".join(f"{byte:08b}" for byte in data), 0

    def u(self, n):
        self.at += n
        if self.at > len(self.bits):
            raise IndexError
        return int(self.bits[self.at - n:self.at] or "0", 2)

    def ue(self):
        zeros = 0
        while not self.u(1):
            zeros += 1
        return (1 << zeros) - 1 + self.u(zeros)


def _ue(value):
    bits = f"{value + 1:b}"
    return "0" * (len(bits) - 1) + bits


def _rewrite(unit):
    """A sequence parameter set, 7.3.2.1.1 in the standard, with another end."""
    raw = unit[1:].replace(b"\0\0\3", b"\0\0")
    r = _Bits(raw)
    profile = r.u(8)
    r.u(16)
    r.ue()
    if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128):
        if r.ue() == 3:
            r.u(1)
        r.ue(), r.ue(), r.u(1)
        if r.u(1):
            raise ValueError("scaling lists")
    r.ue()
    order = r.ue()
    if order == 0:
        r.ue()
    elif order == 1:
        r.u(1), r.ue(), r.ue()
        for _ in range(r.ue()):
            r.ue()
    references = r.ue()
    r.u(1), r.ue(), r.ue()
    if not r.u(1):  # only frames
        r.u(1)
    r.u(1)
    if r.u(1):  # cropped
        r.ue(), r.ue(), r.ue(), r.ue()
    bits = r.bits[:r.at] + "1"
    bits += "00" + "1" + "101" + "0" + "1" + 3 * f"{1:08b}"  # colours as in HD video
    bits += "0" + "0" + "00" + "0"  # nothing on chroma, timing, buffers and fields
    bits += "1" + "1" + _ue(0) + _ue(0) + _ue(16) + _ue(16) + _ue(0) + _ue(max(1, references))  # none are held back
    bits += "1"
    bits += "0" * (-len(bits) % 8)
    out = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
    return unit[:1] + re.sub(rb"\0\0(?=[\0-\3])", b"\0\0\3", out)
