"""Plays video of a Windows screen in a real window of a Mac: the page that shows another computer's screen.

Give it the file that tests/test_video.py leaves behind.
"""

import json
import struct
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path

import AppKit
import av
import objc
import WebKit
from Foundation import NSURL, NSDate, NSMakeRect, NSRunLoop, NSURLRequest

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


films, now, asked = {"h264": packets, "hevc": again("hevc")}, ["h264"], []


class Engine:
    class screens:
        @staticmethod
        def film(of, width, wanted, send):
            asked.append(wanted)
            due = time.monotonic()
            for about, data in films[now[0]]:
                send({"status": "live", "detail": "", "cursor": [.5, .5], **about, "took": 0, "trip": 0}, data)
                due += 1 / 60
                time.sleep(max(0, due - time.monotonic()))
            while True:
                send({"status": "live", "detail": "", "cursor": [.5, .5]}, b"")
                time.sleep(1)

    def do(self, command, args):
        return {"role": "host", "id": "a", "name": "Mac", "look": "teal", "os": "macos", "devices": [], "appearance": "light"}


server, url = window.serve(Engine(), None, None, None)
threading.Thread(target=server.serve_forever, daemon=True).start()
AppKit.NSApplication.sharedApplication().setActivationPolicy_(0)
frame = NSMakeRect(60, 60, 900, 640)
view = WebKit.WKWebView.alloc().initWithFrame_configuration_(frame, WebKit.WKWebViewConfiguration.alloc().init())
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


for codec in films:
    now[0] = codec
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url + "peek?id=b")))
    wait(1)
    ask("""window.found = []; for (const c of ["hev1.1.6.L156.B0", "hvc1.1.6.L156.B0", "avc1.640033", "avc1.42E01F"]) {
        const begun = performance.now(), note = (what) => found.push([c, Math.round(performance.now() - begun), what]);
        try { VideoDecoder.isConfigSupported({ codec: c, codedWidth: 1920, codedHeight: 1080, optimizeForLatency: true }).then((r) => note(r.supported), (e) => note(String(e))); }
        catch (e) { note(String(e)); } }; 1""")
    wait(2)
    print("what it plays:", ask("JSON.stringify([found, document.hidden, document.visibilityState, String(playable)])"))
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url + "peek?id=b")))
    best = ""
    for _ in range(9):
        wait(.5)
        said = ask("""JSON.stringify([isSecureContext, typeof VideoDecoder, String(playable), document.hidden, $("speed").textContent, $("speed").title,
            $("picture").width, $("live").textContent, measured.length, measured.map((m) => Math.round(m.old)).slice(-12)])""")
        if not said.startswith("["):
            print("not yet:", said[:200])
            continue
        best = said if json.loads(said)[4] else best or said
    print(codec, best, "asked for", asked[-1:])
    found = json.loads(best)
    # The last picture, small, is the one that was sent last.
    shown = json.loads(ask("""(() => { const c = document.createElement("canvas"), b = c.getContext("2d"); [c.width, c.height] = [16, 12];
        b.imageSmoothingQuality = "high"; b.drawImage($("picture"), 0, 0, 16, 12); return JSON.stringify([...b.getImageData(0, 0, 16, 12).data]); })()"""))
    decoder = av.CodecContext.create(codec, "r")
    last = [f for _, data in films[codec] for f in decoder.decode(av.Packet(data))][-1].to_image().resize((16, 12))
    off = sum(abs(a - b) for i, pixel in enumerate(last.getdata()) for a, b in zip(pixel, shown[i * 4:i * 4 + 3])) / (16 * 12 * 3)
    print(f"off by {off:.1f} of 255")
    assert codec in found[2] and found[4], f"{codec} does not play"
    assert off < 9, "it shows something else"
    assert sorted(found[9])[len(found[9]) // 2] < 40, "pictures are held back"
print("Video test passed")
