"""Makes video of a Windows screen with the encoder of its graphics chip, or else with the one of Windows."""

import ctypes
import time
from ctypes import wintypes as w

from ..video import RATE, Packet, bitrate, headers, is_key, no_waiting
from .com import check, Com, Failed, guid, library, P

VIDEO = "73646976-0000-0010-8000-00aa00389b71"
FORMAT = "{:08x}-0000-0010-8000-00aa00389b71"
RGB, NV12 = FORMAT.format(22), FORMAT.format(int.from_bytes(b"NV12", "little"))
KINDS = {"h264": FORMAT.format(int.from_bytes(b"H264", "little")), "hevc": FORMAT.format(int.from_bytes(b"HEVC", "little"))}
PROFILE = {"h264": 100, "hevc": 1}
ENCODERS = "f79eac7d-e545-4387-bdee-d647d7bde42a"
CONVERTER = "88753b26-5b24-49bd-b2e7-0c445c78c982"
TRANSFORM = "bf94c121-5b05-4e6f-8000-ba598961414d"
EVENTS = "2cd0bd52-bcd5-4b89-b62c-eadc0c031e7d"
SHUTDOWN = "97ec2ea4-0e42-4937-97ac-9d6d328824e1"
CODEC_API = "901db4c7-31ce-41a2-85dc-8fa0bf41b8da"

MAJOR, SUBTYPE = "48eba18e-f8c9-4687-bf11-0a74c9f96a8f", "f7e34c9a-42e8-4714-b74b-cb29d72c35e5"
SIZE, FRAMES = "1652c33d-d6b2-4012-b834-72030849a37d", "c459a2e8-3d2c-4e44-b132-fee5156c7bb0"
ASPECT, INTERLACE = "c6376a1e-8d0a-4027-be45-6d9a0ad39bb6", "e2724bb8-e676-4806-b4b2-a8d6efb44ccd"
MATRIX, RANGE = "3e23d450-2c75-4d25-a00e-b91670d12327", "c21b8ee5-b956-4071-8daf-325edf5cab11"
BITRATE, PROFILE_IS = "20332624-fb0d-4d9e-bd0d-cbf6786c102e", "ad76a80b-2d5c-4e0b-b375-64e520137036"
STRIDE, SEQUENCE = "644b4e48-1e02-4516-b0eb-c01ca9d49ac6", "3c036de7-3ad0-4c9e-9216-ee6d6ac21cb3"
IS_ASYNC, UNLOCK = "f81a699a-649a-497d-8c73-29f8fed6ad7a", "e5666d6b-3422-4eb6-a421-da7db1f8e207"
TEXTURE, ON_CHIP = "6f15aaf2-d208-4e89-9ab4-489535d34f9c", "206b4fc8-fcf9-4c51-afe3-9764369e33a0"
LOW_LATENCY, NAME = "9c27891a-ed7a-40e1-88e8-b22727a024ee", "314ffbae-5b41-4c95-9c19-4e7d586face3"
OF_CHIP = "1d39518c-e220-4da8-a07f-ba172552d6b1"

RATE_CONTROL, MEAN = "1c0608e9-370c-4710-8a58-cb6181c42423", "f7222374-2144-4815-b550-a37f8e12ee52"
MOST, KEY_EVERY = "9651eae4-39b9-4ebf-85ef-d7f444ec7465", "95f31b26-95a4-41aa-9303-246a7fc6eef1"
KEY_NOW, BETWEEN = "398c1b98-8353-475a-9ef2-8f265d260345", "8d390aac-dc5c-4200-b57f-814d04babab2"

MORE_INPUT, CHANGED, NO_EVENT = 0xC00D6D72, 0xC00D6D61, 0xC00D3E80
NEED_INPUT, HAVE_OUTPUT = 601, 602


class _Output(ctypes.Structure):
    _fields_ = [("stream", w.DWORD), ("sample", P), ("status", w.DWORD), ("events", P)]


class _Info(ctypes.Structure):
    _fields_ = [("flags", w.DWORD), ("size", w.DWORD), ("align", w.DWORD)]


class _Kind(ctypes.Structure):
    _fields_ = [("major", ctypes.c_byte * 16), ("sub", ctypes.c_byte * 16)]


class _Variant(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("value", ctypes.c_ulonglong), ("more", ctypes.c_ulonglong)]


_started = False


def _start():
    """Media Foundation, for as long as the app runs. Windows N does not have it, which is an OSError."""
    global _started
    if not _started:
        cookie = P()
        library("ole32").CoIncrementMTAUsage(ctypes.byref(cookie))  # threads that come and go may all use it
        check("start", library("mfplat").MFStartup(0x20070, 1))
        _started = True


def _new(what, *args):
    """An object from one of the MFCreate functions."""
    found = P()
    check(what, getattr(library("mfplat"), "MFCreate" + what)(*args, ctypes.byref(found)))
    return Com(found)


def _put(attributes, key, value):
    key = ctypes.byref(guid(key))
    if isinstance(value, str):
        code = attributes.call(24, key, ctypes.byref(guid(value)))
    elif isinstance(value, tuple):
        code = attributes.call(22, key, ctypes.c_ulonglong(value[0] << 32 | value[1]))
    else:
        code = attributes.call(21, key, w.UINT(value))
    check("setting", code)


def _number(attributes, key):
    value = w.UINT()
    return value.value if attributes.call(7, ctypes.byref(guid(key)), ctypes.byref(value)) >= 0 else 0


def _type(kind, size, **more):
    made = _new("MediaType")
    for key, value in ((MAJOR, VIDEO), (SUBTYPE, kind), (SIZE, size), (FRAMES, (RATE, 1)), (ASPECT, (1, 1)), (INTERLACE, 2)):
        _put(made, key, value)
    if kind != RGB:  # the colours of HD video
        _put(made, MATRIX, 1)
        _put(made, RANGE, 2)
    for key, value in more.items():
        _put(made, globals()[key], value)
    return made


def _sample(size, at=0, buffer=None):
    buffer = buffer or _new("MemoryBuffer", w.DWORD(size))
    sample = _new("Sample")
    check("buffer", sample.call(42, buffer.pointer))
    sample.call(36, ctypes.c_longlong(at))
    sample.call(38, ctypes.c_longlong(10_000_000 // RATE))
    return sample, buffer


class _Transform:
    """A converter or an encoder: samples in, samples out."""

    def __init__(self, com, takes, gives, manager=None):
        self.com = com
        self.events, self._wanted, self._waiting = None, 0, 0
        try:
            self._agree(takes, gives, manager)
        except BaseException:
            self.close()
            raise

    def _agree(self, takes, gives, manager):
        com, attributes = self.com, None
        try:
            attributes = com.get(8)
        except Failed:
            pass  # it has none
        if attributes:
            try:
                if _number(attributes, IS_ASYNC):
                    _put(attributes, UNLOCK, 1)
                    self.events = com.cast(EVENTS)
                attributes.call(21, ctypes.byref(guid(LOW_LATENCY)), w.UINT(1))
                if manager and _number(attributes, ON_CHIP):
                    check("graphics chip", com.call(23, ctypes.c_int(2), manager.pointer))
            finally:
                attributes.free()
        # An encoder wants to know first what it is to make, the converter what it gets.
        for number, kind in ((16, gives), (15, takes)) if takes.is_nv12 else ((15, takes), (16, gives)):
            check("format", com.call(number, w.DWORD(0), kind.pointer, w.DWORD(0)))

    def begin(self):
        info = _Info()
        check("output", self.com.call(7, w.DWORD(0), ctypes.byref(info)))
        self._own = not info.flags & 0x300  # whether it wants samples to write to
        self._size = info.size
        for message in (0x10000000, 0x10000003):  # streaming begins
            check("begin", self.com.call(23, ctypes.c_int(message), P(0)))

    def _hear(self, enough, seconds):
        """Listen to an encoder that works by itself, until it says enough or some time is over."""
        end = time.monotonic() + seconds
        while not enough():
            found = P()
            code = self.events.call(3, w.DWORD(1), ctypes.byref(found))
            if code & 0xFFFFFFFF == NO_EVENT:
                if time.monotonic() > end:
                    return False
                time.sleep(.0004)
                continue
            check("event", code)
            event, kind = Com(found), w.DWORD()
            event.call(33, ctypes.byref(kind))
            event.free()
            self._wanted += kind.value == NEED_INPUT
            self._waiting += kind.value == HAVE_OUTPUT
        return True

    def work(self, sample):
        """Give it one, and get what it has ready."""
        if self.events:
            if not self._hear(lambda: self._wanted, 1):
                raise Failed("encoder does not go on", 0)
            self._wanted -= 1
        check("input", self.com.call(24, w.DWORD(0), sample.pointer, w.DWORD(0)))
        ready = []
        if self.events:
            self._hear(lambda: self._waiting, .05)
            while self._waiting:
                self._waiting -= 1
                if made := self._take():
                    ready.append(made)
        else:
            while made := self._take():
                ready.append(made)
        return ready

    def _take(self):
        for _ in range(3):
            mine = _sample(self._size) if self._own else None
            out, status = _Output(0, mine[0].pointer if mine else None, 0, None), w.DWORD()
            code = self.com.call(25, w.DWORD(0), w.DWORD(1), ctypes.byref(out), ctypes.byref(status))
            if mine:
                mine[1].free()
            if out.events:
                Com(P(out.events)).free()
            if code >= 0:
                return mine[0] if mine else Com(P(out.sample))
            if mine:
                mine[0].free()
            if code & 0xFFFFFFFF == MORE_INPUT:
                return None
            if code & 0xFFFFFFFF != CHANGED:
                raise Failed("output", code)
            kind = self.com.get(14, w.DWORD(0), w.DWORD(0))  # it has decided on some detail
            check("format", self.com.call(16, w.DWORD(0), kind.pointer, w.DWORD(0)))
            kind.free()
            if self.events:
                return None  # it says when there is something to take
        return None

    def close(self):
        self.com.call(23, ctypes.c_int(0), P(0))  # let go of everything
        if self.events:
            self.events.free()
            try:  # one that works by itself holds on to the graphics chip until it is told to stop
                shutdown = self.com.cast(SHUTDOWN)
                shutdown.call(3)
                shutdown.free()
            except Failed:
                pass
        self.com.free()


def _bytes(sample):
    buffer = sample.get(41)
    data, size = P(), w.DWORD()
    try:
        check("reading", buffer.call(3, ctypes.byref(data), None, ctypes.byref(size)))
        try:
            return ctypes.string_at(data, size.value)
        finally:
            buffer.call(4)
    finally:
        buffer.free()


def _encoders(codec, hardware, chip=None):
    """What Windows knows for this, the best first. chip: only those of this graphics chip, by its number."""
    kinds = _Kind(guid(VIDEO), guid(NV12)), _Kind(guid(VIDEO), guid(KINDS[codec]))
    list_, count = ctypes.POINTER(P)(), w.UINT()
    about = guid(ENCODERS), 0x44 if hardware else 0x41, ctypes.byref(kinds[0]), ctypes.byref(kinds[1])
    if chip:
        only = P()
        check("encoders", library("mfplat").MFCreateAttributes(ctypes.byref(only), w.UINT(1)))
        only = Com(only)
        try:
            check("encoders", only.call(26, ctypes.byref(guid(OF_CHIP)), chip, w.UINT(len(chip))))
            enum = library("mfplat").MFTEnum2
            enum.argtypes = [ctypes.c_byte * 16, w.UINT, P, P, P, P, P]
            check("encoders", enum(*about, only.pointer, ctypes.byref(list_), ctypes.byref(count)))
        finally:
            only.free()
    else:
        enum = library("mfplat").MFTEnumEx
        enum.argtypes = [ctypes.c_byte * 16, w.UINT, P, P, P, P]
        check("encoders", enum(*about, ctypes.byref(list_), ctypes.byref(count)))
    found = [Com(P(list_[i])) for i in range(count.value)]
    library("ole32").CoTaskMemFree(list_)
    return found


def _first(codec, hardware, chip, use):
    """What use(encoder, its name) gives for the first encoder that it does not fail with.

    A PC with two graphics chips has encoders of both, and each only takes pictures from its own.
    """
    found = []
    if chip:
        try:
            found = _encoders(codec, hardware, chip)
        except (Failed, AttributeError):
            pass  # an old Windows does not know which is whose
    found, why = found or _encoders(codec, hardware), Failed(f"no encoder for {codec}", 0)
    try:
        for one in found:
            text = ctypes.create_unicode_buffer(128)
            one.call(12, ctypes.byref(guid(NAME)), text, w.UINT(128), None)
            try:
                return use(one.get(33, ctypes.byref(guid(TRANSFORM))), text.value or "encoder")
            except Failed as e:
                why = e  # such as that of a graphics chip that is turned off
        raise why
    finally:
        for one in found:
            one.free()


class Encoder:
    """Makes video in two steps, which may run at the same time: fetch() gets a picture ready, make() makes it part of the video."""

    def __init__(self, source, width, codec, hardware, on_chip=None, chip=None):
        """Of pictures of the size source. on_chip is a device and a texture on it to take them from, chip the number of
        the graphics chip that they are on.

        Only then are they made as wide as asked: making them smaller takes the processor longer than all the rest.
        """
        _start()
        self.codec, self.source = codec, source
        width = min(width, source[0]) if on_chip else source[0]
        self.size = size = width // 2 * 2, round(source[1] * width / source[0]) // 2 * 2
        self.convert = self.encode = self._manager = self._api = None
        self._headers, self._begun, self._last, self._count = b"", time.perf_counter(), None, 0
        self._texture = on_chip and on_chip[1]
        self.worked = False
        types = []

        def kind(format_, *args, **more):
            types.append(made := _type(format_, *args, **more))
            made.is_nv12 = format_ == NV12
            return made

        try:
            if on_chip:
                token = w.UINT()
                self._manager = _new("DXGIDeviceManager", ctypes.byref(token))
                check("graphics chip", self._manager.call(7, on_chip[0].pointer, token))
            found = P()
            check("converter", library("ole32").CoCreateInstance(
                ctypes.byref(guid(CONVERTER)), None, 1, ctypes.byref(guid(TRANSFORM)), ctypes.byref(found)))
            self.convert = _Transform(Com(found), kind(RGB, source, STRIDE=source[0] * 4), kind(NV12, size), self._manager)
            self.convert.begin()
            bits = self.bits = bitrate(*size)

            def settle(com, name):
                self.how = name + (", all on the chip" if on_chip else "")
                try:
                    self._api = com.cast(CODEC_API)
                    # Free to use little while little happens. Not every encoder knows all of these.
                    for key, value in ((LOW_LATENCY, True), (RATE_CONTROL, 1), (MEAN, bits), (MOST, bits * 2), (BETWEEN, 0), (KEY_EVERY, 0xFFFFFFFF)):
                        self._set(key, value)
                except Failed:
                    pass
                try:
                    self.encode = _Transform(com, kind(NV12, size), kind(KINDS[codec], size, BITRATE=bits, PROFILE_IS=PROFILE[codec]), self._manager)
                    self.encode.begin()
                except BaseException:
                    self._let_go()
                    raise
            _first(codec, hardware, chip if on_chip else None, settle)
        except BaseException:
            self.close()
            raise
        finally:
            for made in types:
                made.free()

    def _set(self, key, value):
        variant = _Variant(11, (0, 0, 0), 0xFFFF) if value is True else _Variant(19, (0, 0, 0), value)
        return self._api.call(9, ctypes.byref(guid(key)), ctypes.byref(variant))

    def limit(self, bits):
        """The bits a second from now on. Those of graphics chips heed it. The one of Windows itself hardly does,
        and then only fewer pictures are on their way at once."""
        self.bits = bits
        if self._api:
            for key, value in ((MEAN, bits), (MOST, bits * 2)):
                self._set(key, value)

    def add(self, address, pitch, key=False):
        """The next picture, from memory, in one go. Gives what is ready, which is mostly this one."""
        return self.make(self.fetch(address, pitch), key)

    def fetch(self, address, pitch):
        """Get the next picture ready, from memory, for make()."""
        width, height = self.source
        sample, buffer = _sample(width * height * 4, self._even())
        try:
            to = P()
            check("writing", buffer.call(3, ctypes.byref(to), None, None))
            if pitch == width * 4:
                ctypes.memmove(to, address, pitch * height)
            else:
                for y in range(height):
                    ctypes.memmove(to.value + y * width * 4, address + y * pitch, width * 4)
            buffer.call(4)
            buffer.call(6, w.DWORD(width * height * 4))
        except BaseException:
            buffer.free()
            sample.free()
            raise
        return self._convert(sample, buffer)

    def fetch_texture(self):
        """The same from the texture."""
        size = self.source[0] * self.source[1] * 4
        surface = _new("DXGISurfaceBuffer", ctypes.byref(guid(TEXTURE)), self._texture.pointer, w.UINT(0), w.BOOL(False))
        surface.call(6, w.DWORD(size))
        return self._convert(*_sample(size, self._even(), surface))

    def _even(self):
        """Times at the same distance, or the converter leaves some out."""
        self._count += 1
        return self._count * 10_000_000 // RATE

    def _convert(self, sample, buffer):
        try:
            made = self.convert.work(sample)
        finally:
            buffer.free()
            sample.free()
        if self._last:
            self._last.free()
        self._last = made[-1] if made else None
        for more in made[:-1]:
            more.free()
        return self.last()

    def last(self):
        """The last picture once more. Making it part of the video again makes it sharper, and brings out one that was held back."""
        return self._last and self._last.share()

    def _now(self):
        return int((time.perf_counter() - self._begun) * 10_000_000)

    def make(self, picture, key=False):
        """The packets that are ready once this picture is in the video. key: it is to stand by itself."""
        if not picture:
            return []
        try:
            if key and self._api:
                self._set(KEY_NOW, 1)
            picture.call(36, ctypes.c_longlong(self._now()))
            picture.call(38, ctypes.c_longlong(10_000_000 // RATE))
            packets = []
            for sample in self.encode.work(picture):
                packets.append(self._pack(_bytes(sample)))
                sample.free()
            self.worked = self.worked or bool(packets)
            return packets
        finally:
            picture.free()

    def _pack(self, data):
        key = is_key(data, self.codec)
        if key:
            own = headers(data, self.codec)
            self._headers = own or self._headers or self._sequence()
            data = data if own else self._headers + data
            if self.codec == "h264":
                data = no_waiting(data)
        return Packet(data, self.codec, key, *self.size, how=self.how)

    def _sequence(self):
        """The headers, where the encoder keeps them apart."""
        kind, data, size = self.encode.com.get(18, w.DWORD(0)), P(), w.UINT()
        code = kind.call(16, ctypes.byref(guid(SEQUENCE)), ctypes.byref(data), ctypes.byref(size))
        found = ctypes.string_at(data, size.value) if code >= 0 else b""
        library("ole32").CoTaskMemFree(data)
        kind.free()
        return found

    def _let_go(self):
        if self._api:
            self._api.free()
            self._api = None
        if self.encode:
            self.encode.close()
            self.encode = None

    def close(self):
        if self._last:
            self._last.free()
            self._last = None
        self._let_go()
        if self.convert:
            self.convert.close()
            self.convert = None
        if self._manager:
            self._manager.free()
            self._manager = None
