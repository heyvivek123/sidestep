"""The menu bar item (macOS) and notification area icon (Windows)."""

import sys
from pathlib import Path

ICON = Path(__file__).parent / "ui" / "icon.png"


def install(show, go_local, quit_app):
    """Add the icon. Returns a function that removes it, or None if there is no tray."""
    if sys.platform == "darwin":
        return _install_macos(show, go_local, quit_app)
    if sys.platform == "win32":
        return _install_windows(show, go_local, quit_app)
    return None


def _install_windows(show, go_local, quit_app):
    import pystray
    from PIL import Image

    icon = pystray.Icon("Sidestep", Image.open(ICON), "Sidestep", pystray.Menu(
        pystray.MenuItem("Open Sidestep", lambda: show(), default=True),
        pystray.MenuItem("Bring the cursor back", lambda: go_local()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Sidestep", lambda: quit_app()),
    ))
    icon.run_detached()
    return icon.stop


def _install_macos(show, go_local, quit_app):
    import AppKit
    import objc
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    class SidestepMenu(AppKit.NSObject):
        def openWindow_(self, sender):
            show()

        def goLocal_(self, sender):
            go_local()

        def quitApp_(self, sender):
            quit_app()

    # Closing the window only hides it, so tell Cmd+Q and logging out apart from
    # that, and bring the window back when the app is opened again.
    def applicationShouldTerminate_(self, app):
        quit_app(terminating=True)
        return AppKit.NSTerminateNow

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        show()
        return True

    objc.classAddMethods(BrowserView.AppDelegate, [
        objc.selector(applicationShouldTerminate_, signature=b"Q@:@"),
        objc.selector(applicationShouldHandleReopen_hasVisibleWindows_, signature=b"Z@:@Z"),
    ])
    kept = {}

    def build():
        target = kept["target"] = SidestepMenu.alloc().init()
        item = kept["item"] = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(
            AppKit.NSSquareStatusItemLength)
        image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            "cursorarrow.motionlines", "Sidestep")
        item.button().setImage_(image)
        menu = AppKit.NSMenu.alloc().init()
        for title, action in (("Open Sidestep", "openWindow:"), ("Bring the cursor back", "goLocal:"),
                              (None, None), ("Quit Sidestep", "quitApp:")):
            if title is None:
                menu.addItem_(AppKit.NSMenuItem.separatorItem())
                continue
            entry = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            entry.setTarget_(target)
            menu.addItem_(entry)
        item.setMenu_(menu)

    AppHelper.callAfter(build)
    return lambda: None  # goes away with the app
