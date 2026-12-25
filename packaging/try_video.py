"""Plays video of a Windows screen in a real window of a Mac: the page that shows another computer's screen.

Give it the file that tests/test_video.py leaves behind.
"""

import base64
import io
import json
import struct
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path

import AppKit
import av
import WebKit
from Foundation import NSURL, NSDate, NSMakeRect, NSRunLoop, NSURLRequest
from PIL import Image, ImageChops, ImageStat

sys.path.insert(0, str(Path(__file__).parent.parent))
from sidestep import video, window

data, packets = Path(sys.argv[1]).read_bytes(), []
while data:
    a, b = struct.unpack(">II", data[:8])
    packets.append((json.loads(data[8:8 + a]), data[8 + a:8 + a + b]))
    data = data[8 + a + b:]
print(len(packets), "pictures", packets[0][0])


def again(codec):
    """The same as another format."""
    decoder, encoder, made = av.CodecContext.create(packets[0][0]["codec"], "r"), av.CodecContext.create("libx265", "w"), []
    encoder.width, encoder.height, encoder.pix_fmt, encoder.time_base = packets[0][0]["width"], packets[0][0]["height"], "yuv420p", Fraction(1, 60)
    encoder.options = {"tune": "zerolatency", "preset": "ultrafast", "x265-params": "log-level=0"}
    for i, (about, data) in enumerate(packets):
        for frame in decoder.decode(av.Packet(data)):
            frame.pts, frame.pict_type = i, 0
            for p in encoder.encode(frame):
                made.append(({**about, "codec": codec, "key": video.is_key(bytes(p), codec), "how": "x265"}, bytes(p)))
    return made


# The Macs of GitHub play and draw no more than some 28 a second.
packets = packets[:40]
PACE = 1 / 12
TIMES = 4  # over and over, as a new window can take seconds to get going there
films, now, asked = {"h264": packets, "hevc": again("hevc")}, ["h264"], []


class Engine:
    class screens:
        @staticmethod
        def film(of, width, wanted, send, what):
            asked.append(wanted)
            due = time.monotonic()
            for about, data in films[now[0]] * TIMES:
                send({"status": "live", "detail": "", "cursor": [.5, .5], **about, "took": 0, "trip": 0}, data)
                due += PACE
                time.sleep(max(0, due - time.monotonic()))
            while True:
                send({"status": "live", "detail": "", "cursor": [.5, .5]}, b"")
                time.sleep(1)

    def do(self, command, args):
        return {"role": "host", "id": "a", "name": "Mac", "look": "teal", "os": "macos", "devices": [], "appearance": "light"}


server, url = window.serve(Engine(), None, None, None)
threading.Thread(target=server.serve_forever, daemon=True).start()
AppKit.NSApplication.sharedApplication().setActivationPolicy_(0)
AppKit.NSApp().finishLaunching()
frame = NSMakeRect(60, 60, 900, 640)
how = WebKit.WKWebViewConfiguration.alloc().init()
# Nobody looks at this window, so it counts as hidden, and those do not ask for pictures.
how.userContentController().addUserScript_(WebKit.WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
    'Object.defineProperty(document, "hidden", { get: () => false })', 0, True))
view = WebKit.WKWebView.alloc().initWithFrame_configuration_(frame, how)
holder = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 15, 2, False)
holder.setContentView_(view)
holder.setLevel_(3)
holder.makeKeyAndOrderFront_(None)
AppKit.NSApp().activateIgnoringOtherApps_(True)


def wait(seconds):
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))


def ask(script):
    answer = []
    view.evaluateJavaScript_completionHandler_(script, lambda value, error: answer.append(str(error) if error else value))
    while not answer:
        wait(.02)
    return answer[0]


def play(codec):
    now[0] = codec
    turn = len(asked)
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url + f"peek?id=b&turn={turn}&film={codec}")))
    best = ""
    for _ in range(12 + int(len(packets) * (TIMES - 1) * PACE / .5)):
        wait(.5)
        said = ask(f"""if (!location.search.endsWith("turn={turn}&film={codec}")) throw "the last page is still there";""" + """JSON.stringify([isSecureContext, typeof VideoDecoder, String(playable), document.hidden, $("speed").textContent, $("speed").title,
            $("picture").width, $("live").textContent, measured.length, measured.map((m) => Math.round(m.old)).slice(-12)])""")
        if not said.startswith("["):
            print("not yet:", said[:200])
            continue
        ask("""window.ages || (() => { window.ages = []; const before = show;
            show = (...all) => { before(...all); ages.push(Math.round(measured.at(-1).old)); }; })()""")
        best = said if json.loads(said)[4] else best or said
    print(codec, best, "asked for", asked[-1:])
    found = json.loads(best)
    # What the window shows at the end has to be the picture that was sent last.
    shown = Image.open(io.BytesIO(base64.b64decode(ask('$("picture").toDataURL("image/png")').partition(",")[2]))).convert("RGB")
    decoder = av.CodecContext.create(codec, "r")
    sent = [f.to_image() for _, data in films[codec] for f in decoder.decode(av.Packet(data))]
    away = [ImageStat.Stat(ImageChops.difference(shown, one)).mean for one in sent]
    away = [sum(one) / 3 for one in away]
    best = min(range(len(sent)), key=away.__getitem__)
    off = away[-1]
    print(f"shows picture {best + 1} of {len(sent)} ({away[best]:.2f} of 255 from it), {off:.2f} from the last, {away[0]:.1f} from the first")
    ages = json.loads(ask("JSON.stringify(ages)"))
    print("how old each was:", ages)
    assert codec in found[2] and found[4], f"{codec} does not play"
    # A screen where little happens has pictures that are as good as the same, and then any of them may come out nearest.
    # One that is behind and looks different is nearer by just that difference.
    assert off - away[best] < .3 and off < 9, "it shows something else"
    assert away[0] - off > 1, "the video hardly changes, so this says nothing"
    # One that holds pictures back shows each of them a turn late, so never sooner than PACE. These Macs stop now and
    # then for up to a second, so what counts is the best stretch: most of ten in a row.
    stretch = min(sorted(ages[i:i + 10])[5] for i in range(len(ages) - 9))
    assert stretch < PACE * 1000 / 2, f"pictures are held back: {stretch} ms"

for codec in films:
    # These Macs can also be busy for a whole film. What is really broken is so every time.
    for left in (2, 1, 0):
        try:
            play(codec)
            break
        except AssertionError as e:
            print(codec, "went wrong:", e)
            if not left:
                raise
print("Video test passed")
