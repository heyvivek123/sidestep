"""Pictures from the cameras of a Mac."""

import threading

import AVFoundation as AV
import CoreMedia
import objc
import Quartz
from libdispatch import dispatch_queue_create

from ..screens import ScreenError
from ..webcam import SIZE

QUALITY = .8
asked = False


class SidestepCameraOutput(objc.lookUpClass("NSObject"),
                           protocols=[objc.protocolNamed("AVCaptureVideoDataOutputSampleBufferDelegate")]):
    webcam = None

    def captureOutput_didOutputSampleBuffer_fromConnection_(self, output, sample, connection):
        picture = CoreMedia.CMSampleBufferGetImageBuffer(sample)
        if picture is not None and self.webcam:
            self.webcam.got(picture)


def names():
    """Those that can be lent. Looked up once the camera is shared, so macOS asks then, and not in the middle of a call."""
    _permission()
    return [str(device.localizedName()) for device in AV.AVCaptureDevice.devicesWithMediaType_(AV.AVMediaTypeVideo)]


def _permission():
    """What macOS says about the camera. It asks the person once."""
    global asked
    status = AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeVideo)
    if status == AV.AVAuthorizationStatusNotDetermined and not asked:
        asked = True
        AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(AV.AVMediaTypeVideo, lambda allowed: None)
    return status


def _allowed():
    status = _permission()
    if status == AV.AVAuthorizationStatusAuthorized:
        return
    if status == AV.AVAuthorizationStatusNotDetermined:
        raise ScreenError("The Mac is asking whether Rybbon may use the camera. Allow it there.")
    raise ScreenError("macOS is blocking the camera. On the Mac, allow Rybbon under System Settings, "
                      "Privacy & Security, Camera.")


class Webcam:
    def __init__(self, name, source=None):
        """name: which camera, or "" for the usual one. source: an input to use instead, for the tests."""
        self._news, self._lock, self._picture = threading.Event(), threading.Lock(), None
        with objc.autorelease_pool():
            if not source:
                _allowed()
                devices = AV.AVCaptureDevice.devicesWithMediaType_(AV.AVMediaTypeVideo)
                device = next((d for d in devices if d.localizedName() == name), None)
                if name and not device:
                    raise ScreenError(f"{name} is not connected to the Mac.")
                device = device or AV.AVCaptureDevice.defaultDeviceWithMediaType_(AV.AVMediaTypeVideo)
                if not device:
                    raise ScreenError("The Mac has no camera that can be used. If its lid is closed, open it.")
                source, error = AV.AVCaptureDeviceInput.deviceInputWithDevice_error_(device, None)
                if not source:
                    raise ScreenError(f"The camera could not be used: {error.localizedDescription()}")
            session = self._session = AV.AVCaptureSession.alloc().init()
            output = AV.AVCaptureVideoDataOutput.alloc().init()
            if not session.canAddInput_(source) or not session.canAddOutput_(output):
                raise ScreenError("The camera could not be used.")
            session.addInput_(source)
            if session.canSetSessionPreset_(AV.AVCaptureSessionPreset1280x720):
                session.setSessionPreset_(AV.AVCaptureSessionPreset1280x720)
            output.setAlwaysDiscardsLateVideoFrames_(True)
            self._output = SidestepCameraOutput.alloc().init()
            self._output.webcam = self
            output.setSampleBufferDelegate_queue_(self._output, dispatch_queue_create(b"sidestep.camera", None))
            session.addOutput_(output)
            session.startRunning()
            self._draw = Quartz.CIContext.context()
            self._colours = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)

    def got(self, picture):
        with self._lock:
            self._picture = picture
        self._news.set()

    def take(self, timeout):
        """The newest picture as JPEG, or None when there is none in this time."""
        if not self._news.wait(timeout):
            return None
        with self._lock:
            self._news.clear()
            picture, self._picture = self._picture, None
        with objc.autorelease_pool():
            image = Quartz.CIImage.imageWithCVPixelBuffer_(picture)
            size = image.extent().size
            scale = max(SIZE[0] / size.width, SIZE[1] / size.height)
            if scale < 1:
                image = image.imageByApplyingTransform_(Quartz.CGAffineTransformMakeScale(scale, scale))
            data = self._draw.JPEGRepresentationOfImage_colorSpace_options_(
                image, self._colours, {Quartz.kCGImageDestinationLossyCompressionQuality: QUALITY})
            return bytes(data) if data else None

    def close(self):
        self._output.webcam = None
        self._session.stopRunning()
        self._session = None
