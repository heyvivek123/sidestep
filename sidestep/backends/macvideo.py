"""Makes video of a Mac's screen, with VideoToolbox. The chip of the Mac does the work."""

import ctypes
import threading
import time

import CoreMedia
import objc
import VideoToolbox as VT

from ..video import RATE, Packet, bitrate, from_mp4, headers_of_mp4, is_key, no_waiting

PROFILE = {"h264": VT.kVTProfileLevel_H264_High_AutoLevel, "hevc": VT.kVTProfileLevel_HEVC_Main_AutoLevel}
KIND = {"h264": CoreMedia.kCMVideoCodecType_H264, "hevc": CoreMedia.kCMVideoCodecType_HEVC}
BURST = .2  # seconds in which a video may take no more than its share
ATOM = {"h264": "avcC", "hevc": "hvcC"}
_release = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation").CFRelease
_release.argtypes, _release.restype = [ctypes.c_void_p], None


class Encoder:
    def __init__(self, size, codec):
        self.codec, self.size = codec, size
        # Without a chip for it, H.265 takes far too long.
        need = {VT.kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder: True} if codec == "hevc" else None
        code, self._session = VT.VTCompressionSessionCreate(None, *size, KIND[codec], need, None, None, None, None, None)
        if code or not self._session:
            raise OSError(f"no encoder: {code}")
        # The session comes as a bare pointer, but the settings are for any kind of session and want the object.
        session = objc.objc_object(c_void_p=self._session.pointerAsInteger)
        self._settings, self.bits = session, bitrate(*size)
        for key, value in ((VT.kVTCompressionPropertyKey_RealTime, True), (VT.kVTCompressionPropertyKey_AllowFrameReordering, False),
                           (VT.kVTCompressionPropertyKey_ProfileLevel, PROFILE[codec]), (VT.kVTCompressionPropertyKey_ExpectedFrameRate, RATE),
                           (VT.kVTCompressionPropertyKey_AverageBitRate, self.bits), (VT.kVTCompressionPropertyKey_MaxKeyFrameInterval, 1_000_000),
                           (VT.kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, 0),
                           (VT.kVTCompressionPropertyKey_PrioritizeEncodingSpeedOverQuality, True)):
            if code := VT.VTSessionSetProperty(session, key, value):  # one that this Mac does not know makes no difference
                print(f"Screen: {key} is not possible here ({code})")
        self._hold()
        VT.VTCompressionSessionPrepareToEncodeFrames(self._session)
        self.how = "VideoToolbox"
        self._made, self._news, self._begun = [], threading.Condition(), time.perf_counter()

    def _hold(self):
        """No picture may take much more than its share, or those after it are late. In bytes and seconds."""
        VT.VTSessionSetProperty(self._settings, VT.kVTCompressionPropertyKey_DataRateLimits, [int(self.bits / 8 * BURST), BURST])

    def limit(self, bits):
        """The bits a second from now on."""
        self.bits = bits
        with objc.autorelease_pool():
            VT.VTSessionSetProperty(self._settings, VT.kVTCompressionPropertyKey_AverageBitRate, bits)
            self._hold()

    def add(self, picture, key=False):
        """The next picture, or the last one once more, which makes it sharper. Gives what is ready, which is mostly this one."""
        with objc.autorelease_pool():  # the threads that come here live as long as the app
            return self._add(picture, key)

    def _add(self, picture, key):
        def done(status, flags, sample):
            with self._news:
                self._made.append((status, sample))
                self._news.notify()

        now = CoreMedia.CMTimeMake(int((time.perf_counter() - self._begun) * 1_000_000), 1_000_000)
        options = {VT.kVTEncodeFrameOptionKey_ForceKeyFrame: True} if key else None
        code, _ = VT.VTCompressionSessionEncodeFrameWithOutputHandler(
            self._session, picture, now, CoreMedia.CMTimeMake(1, RATE), options, None, done)
        if code:
            raise OSError(f"no video: {code}")
        with self._news:
            self._news.wait_for(lambda: self._made, .1)
            made, self._made = self._made, []
        packets = []
        for status, sample in made:
            if status:
                raise OSError(f"no video: {status}")
            if sample is not None:  # else it left one out
                packets.append(self._pack(sample))
        return packets

    def _pack(self, sample):
        block = CoreMedia.CMSampleBufferGetDataBuffer(sample)
        size = CoreMedia.CMBlockBufferGetDataLength(block)
        code, data = CoreMedia.CMBlockBufferCopyDataBytes(block, 0, size, None)
        if code:
            raise OSError(f"no video: {code}")
        data = from_mp4(b"".join(data) if isinstance(data, tuple) else bytes(data))
        key = is_key(data, self.codec)
        if key:
            kind = CoreMedia.CMSampleBufferGetFormatDescription(sample)
            atoms = CoreMedia.CMFormatDescriptionGetExtension(
                kind, CoreMedia.kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms)
            data = headers_of_mp4(bytes(atoms[ATOM[self.codec]]), self.codec) + data
            if self.codec == "h264":
                data = no_waiting(data)
        return Packet(data, self.codec, key, *self.size, how=self.how)

    def close(self):
        if self._session:
            VT.VTCompressionSessionInvalidate(self._session)
            _release(self._session.pointerAsInteger)  # as it came as a pointer, nobody else does this
            self._session = self._settings = None
