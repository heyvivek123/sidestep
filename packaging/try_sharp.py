"""How sharp small text on the extra screen of a Mac arrives. Temporary."""
import base64, io, os, sys, threading, time, traceback
from pathlib import Path
import AppKit, av, objc, Quartz, ScreenCaptureKit, CoreMedia
import VideoToolbox as VT
from Foundation import NSDate, NSMakeRect
from PIL import Image, ImageChops, ImageStat
sys.path.insert(0, str(Path(__file__).parent.parent))
from sidestep.backends import macdisplay, macscreen, macvideo
from sidestep import video

windows = []
def on_main(what):
    done = threading.Event()
    def go():
        try: what()
        except Exception: traceback.print_exc()
        done.set()
    AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(go); done.wait(10)

def text(area):
    def go():
        for w in windows: w.orderOut_(None)
        windows.clear()
        main = AppKit.NSScreen.screens()[0].frame().size.height
        frame = NSMakeRect(area[0], main - area[1] - area[3], 1200, 800)
        w = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 0, 2, False)
        w.setReleasedWhenClosed_(False); w.setLevel_(1000)
        v = AppKit.NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, 1200, 800))
        s = AppKit.NSMutableAttributedString.alloc().init()
        for i in range(48):
            for j, c in enumerate((AppKit.NSColor.blackColor(), AppKit.NSColor.redColor(), AppKit.NSColor.blueColor(), AppKit.NSColor.darkGrayColor())):
                s.appendAttributedString_(AppKit.NSAttributedString.alloc().initWithString_attributes_(
                    f"Small text {i} that has to stay sharp here. ", {AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(13), AppKit.NSForegroundColorAttributeName: c}))
            s.appendAttributedString_(AppKit.NSAttributedString.alloc().initWithString_("\n"))
        v.textStorage().setAttributedString_(s)
        w.setContentView_(v); w.setFrame_display_(frame, True); w.orderFrontRegardless(); windows.append(w)
    on_main(go); time.sleep(1.5)

def shot(area, width):
    content = macscreen._wait(ScreenCaptureKit.SCShareableContent.getShareableContentWithCompletionHandler_, "screens")
    _, ids, _ = Quartz.CGGetDisplaysWithPoint(Quartz.CGPointMake(area[0] + 5, area[1] + 5), 1, None, None)
    d = next(d for d in content.displays() if d.displayID() == ids[0])
    c = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
    c.setWidth_(width); c.setHeight_(width * 9 // 16); c.setShowsCursor_(False)
    f = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(d, [])
    begun = time.perf_counter()
    image = macscreen._wait(lambda h: ScreenCaptureKit.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(f, c, h), "shot")
    took = time.perf_counter() - begun
    rep = AppKit.NSBitmapImageRep.alloc().initWithCGImage_(image)
    out = {}
    for name, kind, props in (("png", 4, {}), ("jpeg95", 3, {AppKit.NSImageCompressionFactor: .95}), ("jpeg90", 3, {AppKit.NSImageCompressionFactor: .9})):
        begun = time.perf_counter(); data = bytes(rep.representationUsingType_properties_(kind, props)); out[name] = data
        print(f"  shot {took*1000:.0f} ms, {name}: {len(data)//1024} KB in {(time.perf_counter()-begun)*1000:.0f} ms")
    return out

BOX = (0, 300, 1200, 1060)
def away(a, b):
    import math
    d = ImageChops.difference(a.crop(BOX), b.crop(BOX))
    grey = ImageChops.difference(a.convert("L").crop(BOX), b.convert("L").crop(BOX))
    db = lambda im: 10 * math.log10(65025 / max(1e-6, sum(x * x for x in ImageStat.Stat(im).rms) / len(im.getbands())))
    return f"{db(grey):.1f}/{db(d):.1f} dB"

def show(name, im):
    out = io.BytesIO(); im.crop((0, 330, 620, 410)).save(out, "PNG"); print(f"CROP {name} {base64.b64encode(out.getvalue()).decode()}")

def film(*args, **more):
    for n in range(6):
        if (last := once(*args, **more)): return last
        print("  macOS gave no picture, try", n + 1); time.sleep(1)
    raise SystemExit("never a picture")

def once(area, width, codec, sharp, bits=None, qp=None, repeats=14, quality=False, busy=False):
    macscreen.REPEATS = repeats
    camera = macscreen.Camera(width, area[:2], (codec,)); camera.bits = bits
    decoder = av.CodecContext.create(codec, "r"); sizes, marks, last, done = [], [], None, False
    end = time.monotonic() + 1.6 + repeats * .06
    while time.monotonic() < end:
        if camera._encoder and not done:
            done = True
            s = camera._encoder._settings
            if qp: print("  qp:", VT.VTSessionSetProperty(s, VT.kVTCompressionPropertyKey_MaxAllowedFrameQP, qp))
            if quality: VT.VTSessionSetProperty(s, VT.kVTCompressionPropertyKey_PrioritizeEncodingSpeedOverQuality, False)
        for p in camera.take(.1) or []:
            for f in decoder.decode(av.Packet(p.data)):
                last = f.to_image(); sizes.append(len(p.data) // 1024); marks.append(away(last, sharp))
    print(f"{codec} bits={bits} qp={qp} repeats={repeats} quality={quality}: KB {sizes}\n   {marks}")
    camera.close()
    return last

def look():
    area = macdisplay.turn_on((1920, 1080), "right"); text(area)
    made = shot(area, 1920); sharp = Image.open(io.BytesIO(made["png"])).convert("RGB"); print(sharp.size)
    for k in ("jpeg95", "jpeg90"): print(k, away(Image.open(io.BytesIO(made[k])).convert("RGB"), sharp))
    y, cb, cr = sharp.convert("YCbCr").split()
    half = lambda c: c.resize((960, 540), 4).resize((1920, 1080), 2)
    print("the best with half the colour:", away(Image.merge("YCbCr", (y, half(cb), half(cr))).convert("RGB"), sharp))
    show("real", sharp)
    for codec in ("h264", "hevc", "h264"):
        im = film(area, 1920, codec, sharp, bits=2_500_000); show(codec + "-new-after-a-hiccup", im)
        macscreen.allowed = lambda bits, size, again: bits
        im = film(area, 1920, codec, sharp, bits=2_500_000, repeats=5); show(codec + "-old-after-a-hiccup", im)
        macscreen.allowed = video.allowed
    macdisplay.turn_off(); time.sleep(1)
    # twice as dense
    screen, descriptor, settings, mode = macdisplay._parts()
    about = descriptor.alloc().init(); about.setQueue_(macdisplay.dispatch_get_global_queue(0, 0)); about.setName_("Rybbon")
    about.setMaxPixelsWide_(3840); about.setMaxPixelsHigh_(2160); about.setSizeInMillimeters_((508, 286))
    about.setVendorID_(0x5259); about.setProductID_(0x4243); about.setSerialNum_(2)
    made = screen.alloc().initWithDescriptor_(about); how = settings.alloc().init(); how.setHiDPI_(1)
    how.setModes_([mode.alloc().initWithWidth_height_refreshRate_(1920, 1080, 60)])
    print("dense:", made.applySettings_(how)); time.sleep(2)
    d = made.displayID(); area = macdisplay._place(d); m = Quartz.CGDisplayCopyDisplayMode(d)
    print(area, Quartz.CGDisplayModeGetPixelWidth(m)); text(area)
    dense = Image.open(io.BytesIO(shot(area, 1920)["png"])).convert("RGB"); show("dense", dense)
    big = Image.open(io.BytesIO(shot(area, 3840)["png"])).convert("RGB"); print(big.size); show("dense-lanczos", big.resize((1920, 1080), 1))
    print("DONE")

def run():
    code = 0
    try: look()
    except BaseException: traceback.print_exc(); code = 1
    sys.stdout.flush(); os._exit(code)

app = AppKit.NSApplication.sharedApplication(); app.setActivationPolicy_(0); app.finishLaunching()
threading.Thread(target=run, daemon=True).start()
app.run()
