"""Records and plays sound on this computer: 48 kHz, stereo, 16 bit.

"system" is everything the computer plays, "mic" is its microphone. Playing "mic"
goes to a virtual cable, because other programs only accept a microphone from a driver.
"""

import array
import re
import sys
import threading
import time

RATE = 48000
FRAME = 4  # bytes: two channels of two bytes
MS = RATE // 1000 * FRAME  # bytes in a millisecond
PERIOD = 5 if sys.platform == "darwin" else 10  # milliseconds handed over at a time; Windows shares no less

# Drivers that pass what is played into them on as a microphone: name, part of the
# playback device's name, where to get it, what other programs should pick.
CABLES = {
    "win32": ("VB-CABLE", "VB-Audio Virtual Cable", "https://vb-audio.com/Cable/", "CABLE Output"),
    "darwin": ("BlackHole", "BlackHole", "https://existential.audio/blackhole/", "BlackHole"),
}
CABLE = CABLES.get(sys.platform)


class SoundError(Exception):
    """A problem worth showing. code is "driver" when a virtual cable is missing."""

    def __init__(self, message, code="error"):
        super().__init__(message)
        self.code = code


class Scope:
    """Remembers the last moments of a stream, for the window to draw."""

    KEEP = 2048 * FRAME

    def __init__(self):
        self._data, self._heard = b"", 0.0

    def add(self, data):
        self._data = (self._data + data)[-self.KEEP:]
        self._heard = time.monotonic()

    def recent(self):
        """Empty once it has gone quiet; some systems send nothing then."""
        return self._data if time.monotonic() - self._heard < 0.25 else b""


class Buffer:
    """Evens out the uneven arrival of sound, with as little delay as the network allows."""

    LEAST, MOST = 8, 150  # milliseconds held in reserve

    def __init__(self):
        self._data = bytearray()
        self._lock = threading.Lock()
        self._playing = False
        self._reserve = self.LEAST
        self._low = None  # least in the buffer during the current second
        self._window = 0
        self._pushed = 0.0
        self._ran_dry = None  # when the sound last ran out

    @property
    def waiting(self):
        """Milliseconds of sound not yet played."""
        return len(self._data) / MS

    def push(self, data):
        with self._lock:
            self._data += data[: len(data) // FRAME * FRAME]
            self._pushed = time.monotonic()
            if self._ran_dry and self._pushed - self._ran_dry < 0.3:  # late, not merely quiet
                self._reserve = min(self.MOST, self._reserve + 10)
            self._ran_dry = None
            too_much = len(self._data) - int(self._reserve + 200) * MS
            if too_much > 0:  # a stalled network delivered everything at once
                self._skip(len(self._data) - int(self._reserve) * MS)

    def pull(self, size):
        """Exactly size bytes, silence where there is nothing to play."""
        with self._lock:
            if not self._playing:
                if len(self._data) < size + int(self._reserve) * MS:
                    if time.monotonic() - self._pushed < 0.1 or len(self._data) < size:
                        return bytes(size)
                self._playing, self._low, self._window = True, None, 0
            out = bytes(self._data[:size])
            del self._data[:size]
            if len(out) < size:
                self._playing, self._ran_dry = False, time.monotonic()
                return out + bytes(size - len(out))
            self._settle(size)
            return out

    def _settle(self, size):
        """The two computers' clocks differ a little, and delay should shrink again."""
        left = len(self._data)
        self._low = left if self._low is None else min(self._low, left)
        self._window += size
        if self._window < 1000 * MS:
            return
        spare = self._low - int(self._reserve) * MS
        if spare > 5 * MS:
            self._skip(min(spare, 20 * MS))
        elif spare < -2 * MS:  # soon enough that there still is something to stretch
            self._stretch(5 * MS // 2)
        self._reserve = max(self.LEAST, self._reserve - 0.1)
        self._low, self._window = None, 0

    def _skip(self, size):
        """Drop size bytes, fading across the cut so that it does not click."""
        size = size // FRAME * FRAME
        fade = 5 * MS
        if len(self._data) < size + fade:
            return
        self._data[: size + fade] = _blend(self._data[:fade], self._data[size:size + fade])

    def _stretch(self, size):
        """Repeat size bytes, fading into the repeat."""
        if len(self._data) >= 2 * size:
            self._data[size:size] = _blend(self._data[size:2 * size], self._data[:size])


def _blend(old, new):
    old, new = array.array("h", old), array.array("h", new)
    n = len(old)
    return array.array("h", ((a * (n - i) + b * i) // n for i, (a, b) in enumerate(zip(old, new)))).tobytes()


def _started(generator):
    next(generator)
    return generator


def _library():
    try:
        import miniaudio
        return miniaudio
    except ImportError as e:
        raise SoundError("Sound is not available on this computer.") from e


class Player:
    """Plays what is pushed. ears are the names of the earphones to play it through, if they are there. Otherwise it is what
    the system uses, which can be a screen with speakers although earphones are in."""

    def __init__(self, what, volume=1.0, ears=(), on_stop=lambda: None):
        ma = _library()
        self.buffer = Buffer()
        self.push = self.buffer.push
        device = _cable(ma) if what == "mic" else _ears(ma, ears)
        if what == "mic":
            _keep_private()
        try:
            # Two periods in the device instead of three, as the buffer already evens things out.
            self._device = _device_class(ma.PlaybackDevice)(
                ma.SampleFormat.SIGNED16, 2, RATE, PERIOD, device, 2, app_name="Rybbon")
            self._device.stop_callback = on_stop
            self.volume = volume
            self._device.start(_started(self._feed()))
        except ma.MiniaudioError as e:
            raise SoundError("No speakers or headphones were found.") from e

    def _feed(self):
        frames = yield b""
        while True:
            frames = yield self.buffer.pull(frames * FRAME)

    @property
    def volume(self):
        return self._volume

    @volume.setter
    def volume(self, value):
        self._volume = min(1.0, max(0.0, float(value)))
        self._device.set_master_volume(self._volume)

    def close(self):
        self._device.stop_callback = None
        self._device.close()


class Capture:
    """Calls emit(bytes) on a thread of its own. keep: also let it be heard here.

    microphone is a name from microphones(), or "" for the one the system uses.
    """

    def __init__(self, what, keep, microphone, emit, on_stop=lambda: None):
        ma = _library()
        self._undo = []
        try:
            device = None
            if what == "mic":
                _allow_microphone()
                device = _microphone(ma, microphone)
            elif sys.platform == "darwin":
                device = self._tap(ma, keep)
            elif sys.platform != "win32":
                raise SoundError("Only Windows and macOS can share the sound they play.")
            loopback = what == "system" and sys.platform == "win32"
            if not (loopback and self._without_us(emit, on_stop)):
                self._device = _device_class(ma.CaptureDevice, ma.lib.ma_device_type_loopback if loopback else None)(
                    ma.SampleFormat.SIGNED16, 2, RATE, PERIOD, device, app_name="Rybbon")
                self._undo.append(self._device.close)
                self._device.stop_callback = on_stop
                self._device.start(_started(self._drain(emit)))
            if loopback and not keep and not _plays_into_cable(ma):
                from .backends import volume
                volume.mute()
                self._undo.append(volume.unmute)
        except BaseException as e:
            self.close()
            if isinstance(e, ma.MiniaudioError) and what == "mic" and e.args[-1] == ma.lib.MA_ACCESS_DENIED:
                raise SoundError("Windows is blocking the microphone. Allow desktop apps to use it under "
                                 "Settings, Privacy & security, Microphone.") from e
            if isinstance(e, ma.MiniaudioError):
                raise SoundError("No microphone was found." if what == "mic"
                                 else "This computer's sound could not be recorded.") from e
            raise

    def _without_us(self, emit, on_stop):
        """Record what Windows plays, without the microphone we may be playing into a cable."""
        from .backends.winloop import Loopback
        try:
            self._device = Loopback(RATE, emit)
        except OSError:  # an older Windows; everything is recorded instead
            return False
        self._undo.append(self._device.close)
        self._device.stop_callback = on_stop
        return True

    @staticmethod
    def _drain(emit):
        while True:
            emit((yield).tobytes())

    def _tap(self, ma, keep):
        from .backends.mactap import NAME, Tap
        tap = Tap(muted=not keep)
        self._undo.append(tap.close)
        devices = ma.Devices()
        for _ in range(20):  # it takes a moment to appear
            for d in devices.get_captures():
                if d["name"] == NAME:
                    return d["id"]
            time.sleep(0.05)
        raise SoundError("This Mac's sound could not be recorded.")

    def close(self):
        while self._undo:
            self._undo.pop()()


def _device_class(kind, type_=None):
    """A miniaudio device with settings it has no arguments for."""
    class Device(kind):
        def _make_context(self, *args):  # called just before the device opens
            if type_ is not None:
                self._devconfig.deviceType = type_
            self._devconfig.noFixedSizedCallback = True  # equal portions would cost a period
            return super()._make_context(*args)

    return Device


def _listed(ma):
    """(name, id, whether it is the main one) of each playback device, and of each that records."""
    devices, new = ma.Devices(), ma.ffi.new
    kinds = [(new("ma_device_info**"), new("ma_uint32*")) for _ in range(2)]
    if ma.lib.ma_context_get_devices(devices._context, *kinds[0], *kinds[1]):
        return [], []
    return [[(ma.ffi.string(d.name).decode(), bytes(ma.ffi.buffer(ma.ffi.addressof(d, "id"))), bool(d.isDefault))
             for d in (found[0][i] for i in range(count[0]))] for found, count in kinds]


def _identifier(id_):
    """What the system itself calls a device."""
    return id_.decode("utf-16-le").split("\0")[0] if sys.platform == "win32" else id_.split(b"\0")[0].decode()


def earphones():
    """Identifiers of the headphones that are plugged in or connected, as the system tells them apart."""
    try:
        if sys.platform == "win32":
            from .backends import volume as system
        elif sys.platform == "darwin":
            from .backends import mactap as system
        else:
            return set()
        return system.earphones()
    except (OSError, UnicodeError):
        return set()


# Many headsets call themselves speakers, but not by name. AB13X is the chip in many earphones for USB-C.
WORN = re.compile(r"head-?(phone|set)|ear-?(phone|bud|pod)|air-?pod|\bbuds|\bab13x", re.I)


def _outputs(ma):
    return _listed(ma)[0]


def main_output():
    """The name of what this computer plays through, if there is anything."""
    return next((name for name, _, main in _outputs(_library()) if main), None)


def has_cable():
    return bool(CABLE) and any(CABLE[1] in name for name, _, _ in _outputs(_library()))


def _plays_into_cable(ma):
    """Whether a virtual cable is the main output. Muting it would silence a shared microphone."""
    return bool(CABLE) and any(main and CABLE[1] in name for name, _, main in _outputs(ma))


def devices():
    """Names of this computer's microphones, without the virtual ones, and what it can play through.

    When its main output is the cable ("leaks"), people who hear a shared microphone also hear
    everything the computer plays.
    """
    try:
        play, record = _listed(_library())  # both at once: this is asked all the time
    except Exception:  # no sound system at all
        play = record = []
    cable = lambda name: bool(CABLE) and CABLE[1] in name
    virtual = [cable[1] for cable in CABLES.values()] + ["Rybbon sound"]
    worn = earphones()
    return (sorted({name for name, _, _ in record if not any(v in name for v in virtual)}),
            {"leaks": any(main and cable(name) for name, _, main in play),
             "others": sorted({name for name, _, _ in play if not cable(name)}),
             "earphones": sorted({name for name, id_, _ in play
                                  if (WORN.search(name) or worn and _identifier(id_) in worn) and not cable(name)})})


def microphones():
    return devices()[0]


def outputs():
    return devices()[1]


def _keep_private():
    """Before a microphone goes into the cable, get everything else that plays here out of it.
    Installing the cable can make it the main output, and then callers hear it all."""
    found = outputs()
    if found["leaks"] and found["others"]:
        likely = ("speaker", "headphone", "headset", "earphone", "realtek")  # rather than a screen
        best = min(found["others"], key=lambda name: not any(word in name.lower() for word in likely))
        try:
            play_through(best)
        except SoundError:
            pass  # the window says what to do


def play_through(name):
    """Make the playback device with this name the computer's main one."""
    for found, id_, _ in _outputs(_library()):
        if found == name:
            break
    else:
        raise SoundError(f"{name} is not connected.")
    try:
        if sys.platform == "win32":
            from .backends.volume import make_main
            make_main(_identifier(id_))
        elif sys.platform == "darwin":
            from .backends.mactap import make_main
            make_main(_identifier(id_))
    except OSError as e:
        raise SoundError(f"{name} could not be chosen. Choose it in this computer's sound settings.") from e


def _ears(ma, names):
    """The device with one of these names, or None if the system plays through one of them anyway."""
    if any(main and name in names for name, _, main in _outputs(ma)):
        return None
    return next((d["id"] for d in ma.Devices().get_playbacks() if d["name"] in names), None)


def _cable(ma):
    if CABLE:
        for d in ma.Devices().get_playbacks():
            if CABLE[1] in d["name"] and "16ch" not in d["name"].lower():
                return d["id"]
        raise SoundError(f"{CABLE[0]} is not installed.", "driver")
    raise SoundError("Only Windows and macOS can receive a microphone.")


def _microphone(ma, name):
    if not name:
        return None
    for d in ma.Devices().get_captures():
        if d["name"] == name:
            return d["id"]
    raise SoundError(f"{name} is not connected. Connect it or choose another microphone.")


def _allow_microphone():
    if sys.platform != "darwin":
        return
    import ctypes
    import objc
    # Not objc.loadBundle: it wraps every class there is, which takes 250 MB.
    ctypes.CDLL("/System/Library/Frameworks/AVFoundation.framework/AVFoundation")
    # 1 is restricted, 2 is denied. While undecided, opening the microphone asks.
    if objc.lookUpClass("AVCaptureDevice").authorizationStatusForMediaType_("soun") in (1, 2):
        raise SoundError("macOS is blocking the microphone. Allow Rybbon under System Settings, "
                         "Privacy & Security, Microphone.")
