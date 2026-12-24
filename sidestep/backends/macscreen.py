"""Pictures of a Mac's screen, from ScreenCaptureKit. It hands one over only when something changed."""

import platform
import threading

import objc
import Quartz

from ..screens import QUALITY, ScreenError

if tuple(int(part) for part in platform.mac_ver()[0].split(".")[:2]) < (12, 3):
    raise ScreenError("Showing this Mac's screen needs macOS 12.3 or newer.")

import CoreMedia
import ScreenCaptureKit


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
    def __init__(self, width, near):
        if not Quartz.CGPreflightScreenCaptureAccess():
            Quartz.CGRequestScreenCaptureAccess()  # asks the first time only
            raise ScreenError(
                "This Mac has to allow it first. There, turn on Sidestep under System Settings, Privacy & Security, "
                "Screen & System Audio Recording. Then quit Sidestep and open it again.")
        self._news, self._lock = threading.Event(), threading.Lock()
        self._picture = self._problem = self._stream = None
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
            width = min(width, int(pixels))
            how = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
            how.setWidth_(width)
            how.setHeight_(round(width * bounds.size.height / bounds.size.width))
            how.setMinimumFrameInterval_(CoreMedia.CMTimeMake(1, 20))
            how.setShowsCursor_(False)
            what = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(source, [])
            self._output = SidestepScreenOutput.alloc().init()
            self._output.camera = self
            self._stream = ScreenCaptureKit.SCStream.alloc().initWithFilter_configuration_delegate_(what, how, self._output)
            added, error = self._stream.addStreamOutput_type_sampleHandlerQueue_error_(self._output, 0, None, None)
            if not added:
                raise ScreenError(f"The Mac would not show its screen: {error.localizedDescription()}")
            _wait(self._stream.startCaptureWithCompletionHandler_, "start")
            self._draw = Quartz.CIContext.context()
            self._colours = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)

    def got(self, picture, problem=None):
        with self._lock:
            self._picture, self._problem = picture or self._picture, problem or self._problem
        self._news.set()

    def take(self, timeout):
        """The newest picture as JPEG, or None when nothing changes in this time."""
        if not self._news.wait(timeout):
            return None
        with self._lock:
            self._news.clear()
            picture, self._picture = self._picture, None
        if self._problem:
            raise ScreenError(f"The Mac stopped showing its screen: {self._problem}")
        if picture is None:
            return None
        with objc.autorelease_pool():
            data = self._draw.JPEGRepresentationOfImage_colorSpace_options_(
                Quartz.CIImage.imageWithCVPixelBuffer_(picture), self._colours,
                {Quartz.kCGImageDestinationLossyCompressionQuality: QUALITY / 100})
            return bytes(data) if data else None

    def close(self):
        if self._stream:
            self._output.camera = None
            self._stream.stopCaptureWithCompletionHandler_(None)
            self._stream = self._picture = None
