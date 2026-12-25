"""Pictures of a Mac's screen, from ScreenCaptureKit. It hands one over only when something changed."""

import platform
import threading
import time

import objc
import Quartz

from ..screens import QUALITY, ScreenError
from ..video import CODECS, RATE, REPEATS, allowed

if tuple(int(part) for part in platform.mac_ver()[0].split(".")[:2]) < (12, 3):
    raise ScreenError("Showing this Mac's screen needs macOS 12.3 or newer.")

import CoreMedia
import ScreenCaptureKit


_useless = []  # formats of video that did not work here


class SidestepScreenOutput(objc.lookUpClass("NSObject"),
                           protocols=[objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]):
    camera = None

    def stream_didOutputSampleBuffer_ofType_(self, stream, sample, kind):
        picture = CoreMedia.CMSampleBufferGetImageBuffer(sample)
        if picture is not None and self.camera:  # there is none while nothing changes
            self.camera.got(picture)

    def stream_didStopWithError_(self, stream, error):
        if self.camera:
            self.camera.got(None, str(error.localizedDescription()) if error else "It stopped.")


def _wait(start, name):
    """Call something that answers through a block, and wait for that."""
    done, answer = threading.Event(), []

    def answered(*found):  # must return nothing: macOS ends the app over it
        answer.extend(found)
        done.set()

    start(answered)
    if not done.wait(8):
        raise ScreenError(f"The Mac did not answer ({name}).")
    if answer[-1] is not None:
        raise ScreenError(f"The Mac would not show its screen: {answer[-1].localizedDescription()}")
    return answer[0]


class Camera:
    def __init__(self, width, near, video=()):
        if not Quartz.CGPreflightScreenCaptureAccess():
            Quartz.CGRequestScreenCaptureAccess()  # asks the first time only
            raise ScreenError(
                "This Mac has to allow it first. There, turn on Rybbon under System Settings, Privacy & Security, "
                "Screen & System Audio Recording. Then quit Rybbon and open it again.")
        self._news, self._lock = threading.Event(), threading.Lock()
        self._picture = self._problem = self._stream = self._encoder = self._last = self._draw = None
        self._formats, self._again = [c for c in CODECS if c in video and c not in _useless], 0
        self.key = False  # whether the next picture has to stand by itself
        self.bits = None  # that a video may take a second, if it is to be fewer than usual
        display = Quartz.CGMainDisplayID()
        if near:
            _, ids, count = Quartz.CGGetDisplaysWithPoint(Quartz.CGPointMake(*near), 1, None, None)
            display = ids[0] if count else display
        bounds = Quartz.CGDisplayBounds(display)
        self.area = bounds.origin.x, bounds.origin.y, bounds.size.width, bounds.size.height
        with objc.autorelease_pool():
            content = _wait(ScreenCaptureKit.SCShareableContent.getShareableContentWithCompletionHandler_, "screens")
            source = next((d for d in content.displays() if d.displayID() == display), None)
            if source is None:
                raise ScreenError("That screen is off.")
            pixels = Quartz.CGDisplayModeGetPixelWidth(Quartz.CGDisplayCopyDisplayMode(display)) or bounds.size.width
            width = min(width, int(pixels)) // 2 * 2
            self._size = width, round(width * bounds.size.height / bounds.size.width) // 2 * 2
            how = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
            how.setWidth_(width)
            how.setHeight_(self._size[1])
            how.setMinimumFrameInterval_(CoreMedia.CMTimeMake(1, RATE if self._formats else 20))
            if self._formats:  # as an encoder takes it, in the colours of HD video
                how.setPixelFormat_(int.from_bytes(b"420v", "big"))
                how.setColorMatrix_(Quartz.kCGDisplayStreamYCbCrMatrix_ITU_R_709_2)
                how.setQueueDepth_(5)
            how.setShowsCursor_(False)
            what = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(source, [])
            self._output = SidestepScreenOutput.alloc().init()
            self._output.camera = self
            self._stream = ScreenCaptureKit.SCStream.alloc().initWithFilter_configuration_delegate_(what, how, self._output)
            added, error = self._stream.addStreamOutput_type_sampleHandlerQueue_error_(self._output, 0, None, None)
            if not added:
                raise ScreenError(f"The Mac would not show its screen: {error.localizedDescription()}")
            _wait(self._stream.startCaptureWithCompletionHandler_, "start")

    def got(self, picture, problem=None):
        with self._lock:
            self._picture, self._problem = picture or self._picture, problem or self._problem
        self._news.set()

    def take(self, timeout):
        """The newest picture, or None when nothing changes in this time: JPEG, or packets of video if that was asked for."""
        with objc.autorelease_pool():
            return self._take(timeout)

    def _take(self, timeout):
        restless = self._last is not None and (self._again or self.key)
        if not self._news.wait(.05 if restless else timeout):
            return self._film(None) if restless else None
        with self._lock:
            self._news.clear()
            picture, self._picture = self._picture, None
        if self._problem:
            raise ScreenError(f"The Mac stopped showing its screen: {self._problem}")
        if picture is None:
            return None
        if self._formats:
            return self._film(picture)
        return self._jpeg(picture)

    def _jpeg(self, picture):
        if not self._draw:  # video does without, and it takes a lot of memory
            self._draw = Quartz.CIContext.context()
            self._colours = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)
        data = self._draw.JPEGRepresentationOfImage_colorSpace_options_(
            Quartz.CIImage.imageWithCVPixelBuffer_(picture), self._colours,
            {Quartz.kCGImageDestinationLossyCompressionQuality: QUALITY / 100})
        return bytes(data) if data else None

    def _film(self, picture):
        begun = time.perf_counter()
        self._again = REPEATS if picture is not None else self._again - (self._again > 0)
        self._last = picture if picture is not None else self._last
        while self._formats:
            try:
                if not self._encoder:
                    from .macvideo import Encoder
                    self._encoder, self.key = Encoder(self._size, self._formats[0]), True
                    print(f"Screen: video of {self._size[0]} x {self._size[1]} as {self._formats[0]}")
                key, self.key = self.key, False
                bits = allowed(self.bits, self._size, self._again)
                if bits and bits != self._encoder.bits:
                    self._encoder.limit(bits)
                packets = self._encoder.add(self._last, key)
                break
            except (OSError, ImportError) as e:
                print(f"Screen: no video as {self._formats[0]} ({e})")
                _useless.append(self._formats.pop(0))
                self._end_film()
        else:
            return self._jpeg(self._last)
        for packet in packets:
            packet.took = time.perf_counter() - begun
        return packets or None

    def _end_film(self):
        if self._encoder:
            self._encoder.close()
            self._encoder = None

    def close(self):
        self._end_film()
        self._last = None
        if self._draw:
            self._draw.clearCaches()  # macOS would keep some 20 MB for a while
        if self._stream:
            self._output.camera = None
            self._stream.stopCaptureWithCompletionHandler_(None)
            self._stream = self._picture = self._draw = None
