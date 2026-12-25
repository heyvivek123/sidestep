"""The parts outside the page: tray icon, menu bar item and title bar."""

import sys
from pathlib import Path

ICON = Path(__file__).parent / "ui" / "icon.png"
MENU_ICON = ICON.with_name("menu.png")  # for the menu bar of a Mac


def install(show, open_panel, go_local, quit_app, may_end):
    """Add the icon. Returns a function that removes it, or None if there is no tray.

    may_end(system) is asked on a Mac when the app should end, with whether that is
    because the user logs out or shuts down. It returns whether the app does.
    """
    if sys.platform == "darwin":
        return _install_macos(show, open_panel, go_local, quit_app, may_end)
    if sys.platform == "win32":
        return _install_windows(show, open_panel, go_local, quit_app)
    return None


def _install_windows(show, open_panel, go_local, quit_app):
    import pystray
    from PIL import Image

    icon = pystray.Icon("Rybbon", Image.open(ICON), "Rybbon", pystray.Menu(
        pystray.MenuItem("Quick panel", lambda: open_panel(), default=True, visible=False),  # a click on the icon
        pystray.MenuItem("Open Rybbon", lambda: show()),
        pystray.MenuItem("Bring the cursor back", lambda: go_local()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Rybbon", lambda: quit_app()),
    ))
    icon.run_detached()
    return icon.stop


_mac = {}  # what has to stay alive, and the menu bar item for the panel to open from


def _install_macos(show, open_panel, go_local, quit_app, may_end):
    import AppKit
    import objc
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    class SidestepMenu(AppKit.NSObject):
        def clicked_(self, sender):
            event = AppKit.NSApp.currentEvent()
            other = event and (event.type() == AppKit.NSEventTypeRightMouseUp
                               or event.modifierFlags() & AppKit.NSEventModifierFlagControl)
            if not other:
                open_panel()
                return
            item = _mac["item"]
            item.setMenu_(_mac["menu"])  # with a menu, a click opens that instead
            item.button().performClick_(None)
            item.setMenu_(None)

        def openWindow_(self, sender):
            show()

        def goLocal_(self, sender):
            go_local()

        def quitApp_(self, sender):
            quit_app()

        def powerOff_(self, notification):
            _mac["ending"] = True

    # Cmd+Q only closes the window, and so does Quit in the Dock. Logging out and
    # shutting down say so in their request.
    def applicationShouldTerminate_(self, app):
        event = AppKit.NSAppleEventManager.sharedAppleEventManager().currentAppleEvent()
        reason = event and event.attributeDescriptorForKeyword_(int.from_bytes(b"why?", "big"))
        ends = may_end(bool(reason) or _mac.get("ending", False))
        return AppKit.NSTerminateNow if ends else AppKit.NSTerminateCancel

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        show()
        return True

    objc.classAddMethods(BrowserView.AppDelegate, [
        applicationShouldTerminate_, applicationShouldHandleReopen_hasVisibleWindows_])

    def build():
        target = _mac["target"] = SidestepMenu.alloc().init()
        AppKit.NSWorkspace.sharedWorkspace().notificationCenter().addObserver_selector_name_object_(
            target, "powerOff:", AppKit.NSWorkspaceWillPowerOffNotification, None)
        item = _mac["item"] = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(
            AppKit.NSSquareStatusItemLength)
        button = item.button()
        button.setImage_(menu_icon())
        button.setTarget_(target)
        button.setAction_("clicked:")
        button.sendActionOn_(AppKit.NSEventMaskLeftMouseUp | AppKit.NSEventMaskRightMouseUp)
        menu = _mac["menu"] = AppKit.NSMenu.alloc().init()
        for title, action in (("Open Rybbon", "openWindow:"), ("Bring the cursor back", "goLocal:"),
                              (None, None), ("Quit Rybbon", "quitApp:")):
            if title is None:
                menu.addItem_(AppKit.NSMenuItem.separatorItem())
                continue
            entry = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            entry.setTarget_(target)
            menu.addItem_(entry)

    AppHelper.callAfter(build)
    return lambda: None  # goes away with the app


def menu_icon():
    """The icon in the menu bar. A template: macOS makes it white or black to suit the bar."""
    import AppKit
    image = AppKit.NSImage.alloc().initWithContentsOfFile_(str(MENU_ICON))
    image.setSize_((18, 18))
    image.setTemplate_(True)
    image.setAccessibilityDescription_("Rybbon")
    return image


def in_dock(on):
    """On a Mac, show the app in the Dock only while its window is open."""
    if sys.platform == "darwin":
        import AppKit
        from PyObjCTools import AppHelper
        AppHelper.callAfter(AppKit.NSApp.setActivationPolicy_, AppKit.NSApplicationActivationPolicyRegular if on
                            else AppKit.NSApplicationActivationPolicyAccessory)


def screen_scale():
    """How many pixels of the main screen the window system counts as one."""
    if sys.platform != "win32":
        return 1
    import ctypes
    return ctypes.windll.user32.GetDpiForSystem() / 96


def fill_screen(window):
    """Have a window that stays in front of others fill the screen, or stop that."""
    if sys.platform != "darwin":
        window.toggle_fullscreen()
        return
    import AppKit
    from PyObjCTools import AppHelper

    def toggle():
        own = window.native
        filled = own.styleMask() & AppKit.NSWindowStyleMaskFullScreen
        # macOS lets only windows of the normal level fill the screen.
        own.setLevel_(AppKit.NSStatusWindowLevel if filled else AppKit.NSNormalWindowLevel)
        own.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorFullScreenPrimary)
        AppKit.NSApp.activateIgnoringOtherApps_(True)
        own.toggleFullScreen_(None)

    AppHelper.callAfter(toggle)


def cover_screen(window):
    """Have a window without a frame cover the screen, with the menu bar and the Dock, in every space. Unlike with
    fill_screen, nothing moves aside for it, and it works while another app is in use."""
    if sys.platform != "darwin":
        return  # it was made that way
    import AppKit
    from PyObjCTools import AppHelper

    def cover():
        own = window.native
        own.setStyleMask_(AppKit.NSWindowStyleMaskBorderless)
        own.setLevel_(AppKit.NSStatusWindowLevel + 1)
        own.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorStationary
                                   | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
        own.setFrame_display_((own.screen() or AppKit.NSScreen.mainScreen()).frame(), True)
        own.orderFrontRegardless()

    AppHelper.callAfter(cover)


def to_front():
    """Let a dialog that is about to open come in front of other apps."""
    if sys.platform == "darwin":
        import AppKit
        from PyObjCTools import AppHelper
        AppHelper.callAfter(AppKit.NSApp.activateIgnoringOtherApps_, True)


def sleep_when_minimised(window):
    """On Windows, a page goes on drawing in a window that is minimised, unless it is told that nobody sees it."""
    if sys.platform != "win32":
        return
    from System import Func, Type
    from System.Windows.Forms import FormWindowState

    def tell():  # the page may be another one than at first, see restore_page
        window.native.browser.webview.Visible = window.native.WindowState != FormWindowState.Minimized

    def changed():
        try:
            window.native.BeginInvoke(Func[Type](tell))  # on the thread of the windows
        except Exception as e:  # it is closing
            print(f"A window could not be told whether it is seen: {e!r}")

    window.events.minimized += changed
    window.events.restored += changed
    window.events.maximized += changed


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
