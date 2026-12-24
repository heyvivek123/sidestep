"""The camera of a real Mac. The machines that test this have none, so their screen stands in for it."""

import io
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="for macOS")


def test_pictures_come_as_from_a_camera():
    import AVFoundation as AV
    import Quartz
    from PIL import Image

    from sidestep.backends.macwebcam import Webcam
    if not Quartz.CGPreflightScreenCaptureAccess():
        pytest.skip("may not look at the screen here")
    source = AV.AVCaptureScreenInput.alloc().initWithDisplayID_(Quartz.CGMainDisplayID())
    source.setMinFrameDuration_(AV.CMTimeMake(1, 30)) if hasattr(AV, "CMTimeMake") else None
    webcam = Webcam("", source)
    try:
        pictures = [webcam.take(5) for _ in range(5)]
    finally:
        webcam.close()
    assert all(pictures)
    print("a picture of", Image.open(io.BytesIO(pictures[-1])).size, len(pictures[-1]), "bytes")


def test_without_a_camera_it_says_so():
    from sidestep.backends.macwebcam import Webcam, names
    from sidestep.screens import ScreenError
    if names():
        pytest.skip("there is one")
    with pytest.raises(ScreenError) as problem:
        Webcam("")
    print("said:", problem.value)
