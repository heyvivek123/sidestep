"""The parts outside the page: tray icon, menu bar item and title bar."""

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
        applicationShouldTerminate_, applicationShouldHandleReopen_hasVisibleWindows_])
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


def free_page(window):
    """Give back the memory and processor time of the page inside a hidden window."""
    if sys.platform == "darwin":
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView

        def free():
            view = BrowserView.instances[window.uid].webview
            if view.respondsToSelector_("_killWebContentProcessAndResetState"):
                view._killWebContentProcessAndResetState()
            else:
                window.load_url("about:blank")

        AppHelper.callAfter(free)
    elif sys.platform == "win32":
        from System import Func, Type

        def free():
            view = window.native.browser.webview
            window.native.browser.clear_user_data()  # also ends the browser's processes
            window.native.Controls.Remove(view)

        window.native.Invoke(Func[Type](free))


def restore_page(window, url):
    """Undo free_page."""
    if sys.platform == "darwin":
        window.load_url(url)
    elif sys.platform == "win32":
        from System import Func, Type
        from webview.platforms import winforms
        from webview.platforms.edgechromium import EdgeChrome

        def restore():
            form = window.native
            form.browser = EdgeChrome(form, window, winforms.cache_dir)
            form.webview = form.browser.webview

        window.native.Invoke(Func[Type](restore))


def set_appearance(window, mode):
    """Match the title bar to the page."""
    if sys.platform == "darwin":
        import AppKit
        from PyObjCTools import AppHelper
        name = {"light": AppKit.NSAppearanceNameAqua, "dark": AppKit.NSAppearanceNameDarkAqua}.get(mode)
        look = AppKit.NSAppearance.appearanceNamed_(name) if name else None
        AppHelper.callAfter(AppKit.NSApp.setAppearance_, look)
    elif sys.platform == "win32":
        import ctypes
        import winreg
        dark = mode == "dark"
        if mode == "system":
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                dark = not winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
        value = ctypes.c_int(dark)
        handle = ctypes.c_void_p(window.native.Handle.ToInt64())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(value), 4)
