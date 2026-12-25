"""Does the quick panel keep a menu bar that hides by itself in place? Only for a Mac at GitHub: it changes a setting."""

import subprocess
import time

import AppKit
import Quartz
from PIL import Image, ImageChops, ImageStat

from sidestep import panel, tray

app = AppKit.NSApplication.sharedApplication()
app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
item = tray._mac["item"] = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSSquareStatusItemLength)
item.button().setImage_(tray.menu_icon())


def wait(seconds):
    end = time.time() + seconds
    while time.time() < end:
        AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.05))


def mouse(x, y):
    for step in range(5):  # a real one arrives in steps
        event = Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x + step, y), 0)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        wait(0.05)


def strip():
    subprocess.run(["screencapture", "-x", "bar.png"], check=True)
    image = Image.open("bar.png").convert("RGB")
    return image.crop((0, 0, image.width, image.height * 24 // int(AppKit.NSScreen.mainScreen().frame().size.height)))


def look(name):
    now = strip()
    differs = sum(ImageStat.Stat(ImageChops.difference(now, hidden)).mean) if hidden else 0
    windows = [(w["kCGWindowOwnerName"], w["kCGWindowLayer"], dict(w["kCGWindowBounds"])["Y"], w.get("kCGWindowAlpha"))
               for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
               if w["kCGWindowLayer"] in (24, 25, 26)]
    print(f"{name:34} differs {differs:7.2f}  icon {item.button().window().frame().origin.y:.0f}  {windows[:4]}", flush=True)


hidden = None
wait(2)
always = strip()
subprocess.run(["defaults", "write", "NSGlobalDomain", "_HIHideMenuBar", "-bool", "true"], check=True)
AppKit.NSDistributedNotificationCenter.defaultCenter().postNotificationName_object_userInfo_deliverImmediately_(
    "AppleInterfaceMenuBarHidingChangedNotification", None, None, True)
mouse(400, 500)
wait(4)
hidden = strip()
print("always there against hidden:", sum(ImageStat.Stat(ImageChops.difference(always, hidden)).mean))
for hold in (False, True, False, True):
    mouse(500, 300)
    mouse(500, 0)
    wait(1.5)
    look("mouse at the top")
    if hold:
        panel.hold_menu_bar(True)
    mouse(500, 60)
    mouse(500, 300)
    wait(1.5)
    look(f"mouse away, held {hold}")
    wait(4)
    look(f"4 s later, held {hold}")
    if hold:
        panel.hold_menu_bar(False)
        wait(2)
        look("let go")
subprocess.run(["defaults", "delete", "NSGlobalDomain", "_HIHideMenuBar"], check=False)
