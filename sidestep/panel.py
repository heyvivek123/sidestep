"""The quick panel: a small window without a frame that opens from the menu bar or the
taskbar, and closes as soon as something else is clicked.

It has its own web view, made when it opens and given up a little after it closes,
because a page needs far more memory than the rest of the app.
"""

import shutil
import sys
import tempfile
import threading
import time

WIDTH = 372  # as in ui/app.css
KEEP = 8  # seconds it stays ready to open again at once


def make(window, url, dark, quit_app):
    """The panel for this system, or None. dark() tells whether the page will be dark."""
    kind = {"darwin": _Mac, "win32": _Windows}.get(sys.platform)
    return kind(window, url, dark, quit_app) if kind else None


class Panel:
    """Everything with an underscore runs on the thread of the system's windows."""

    def __init__(self, window, url, dark, quit_app):
        self.window, self.url, self.dark, self.quit_app = window, url, dark, quit_app
        self.height = None  # known once the page has drawn itself
        self.visible = False  # or about to be
        self.made = self.shown = False
        self.closed = 0.0
        self.timer = None

    def toggle(self):
        self.run(self._toggle)

    def close(self):
        self.run(self._close)

    def set_height(self, height):
        self.run(lambda: self._set_height(max(60, min(height, 900))))

    def free(self):
        self.run(self._free)

    def _toggle(self):
        if self.visible:
            self._close()
        # A click on the icon while it is open has just closed it.
        elif time.monotonic() - self.closed > 0.4:
            self.visible = True
            if self.timer:
                self.timer.cancel()
            if not self.made:
                self.height = None
                self._make()
                self.made = True
            if self.height:
                self._appear()

    def _set_height(self, height):
        self.height = height
        if self.visible:
            self._appear()

    def _appear(self):
        self._show()
        if not self.shown:
            self.shown = True
            print(f"Quick panel opened, {self._where()}")

    def _close(self):
        if not self.visible:
            return
        self.visible = self.shown = False
        self.closed = time.monotonic()
        self._hide()
        self.timer = threading.Timer(KEEP, self.free)
        self.timer.daemon = True
        self.timer.start()

    def _free(self):
        if self.made and not self.visible:
            self.made = False
            self._drop()


class _Mac(Panel):
    def run(self, action):
        from PyObjCTools import AppHelper
        AppHelper.callAfter(action)

    def _make(self):
        import AppKit
        import WebKit

        size = AppKit.NSMakeRect(0, 0, WIDTH, 400)
        # Not activating: the app that is in use stays the active one, and Rybbon's own window where it is.
        self.panel = panel = _mac_panel_class().alloc().initWithContentRect_styleMask_backing_defer_(
            size, AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel,
            AppKit.NSBackingStoreBuffered, False)
        panel.quit_app = self.quit_app
        panel.setReleasedWhenClosed_(False)
        panel.setLevel_(AppKit.NSPopUpMenuWindowLevel)
        panel.setHidesOnDeactivate_(False)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                                     | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
        view = self.view = WebKit.WKWebView.alloc().initWithFrame_configuration_(
            size, WebKit.WKWebViewConfiguration.alloc().init())
        view.setWantsLayer_(True)
        view.layer().setCornerRadius_(26)
        view.layer().setMasksToBounds_(True)
        panel.setContentView_(view)
        view.loadRequest_(AppKit.NSURLRequest.requestWithURL_(AppKit.NSURL.URLWithString_(self.url)))
        self.key = AppKit.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            AppKit.NSWindowDidResignKeyNotification, panel, None, lambda notification: self._close())
        self.clicks = None
        # Some macOS versions treat a page in a window that is not on screen as asleep, so
        # put it there unseen until its height is known.
        panel.setAlphaValue_(0)
        self._place(400)
        panel.orderFrontRegardless()

    def _place(self, height):
        import AppKit
        icon = _icon_window()
        near, screen = icon.frame(), icon.screen() or AppKit.NSScreen.mainScreen()
        area = screen.visibleFrame()
        left, right = area.origin.x + 8, area.origin.x + area.size.width - WIDTH - 8
        x = max(left, min(right, near.origin.x + near.size.width / 2 - WIDTH / 2))
        self.panel.setFrame_display_(AppKit.NSMakeRect(x, near.origin.y - 6 - height, WIDTH, height), True)

    def _show(self):
        import AppKit
        self._place(self.height)
        self.panel.setAlphaValue_(1)
        self.panel.invalidateShadow()
        if not self.panel.isKeyWindow():
            self.panel.makeKeyAndOrderFront_(None)
        if not self.clicks:
            self.clicks = AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                AppKit.NSEventMaskLeftMouseDown | AppKit.NSEventMaskRightMouseDown, lambda event: self._close())
            hold_menu_bar(True)

    def _where(self):
        frame, icon = self.panel.frame(), _icon_window().frame()
        return (f"{frame.size.width:.0f} x {frame.size.height:.0f} at {frame.origin.x:.0f}, {frame.origin.y:.0f}, "
                f"icon at {icon.origin.x:.0f}, {icon.origin.y:.0f}, on screen {self.panel.isVisible()}")

    def _hide(self):
        import AppKit
        if self.clicks:
            AppKit.NSEvent.removeMonitor_(self.clicks)
            self.clicks = None
            hold_menu_bar(False)
        self.panel.orderOut_(None)

    def _drop(self):
        import AppKit
        AppKit.NSNotificationCenter.defaultCenter().removeObserver_(self.key)
        self.panel.setContentView_(None)
        self.panel.close()
        self.panel = self.view = self.key = None


def hold_menu_bar(on):
    """Keep a menu bar that hides by itself in place, as it does for a menu. This is what menus tell the system."""
    import AppKit
    AppKit.NSDistributedNotificationCenter.defaultCenter().postNotificationName_object_userInfo_deliverImmediately_(
        f"com.apple.HIToolbox.{'begin' if on else 'end'}MenuTrackingNotification", None, None, True)
    _icon_button().highlight_(on)


def _icon_button():
    from .tray import _mac
    return _mac["item"].button()


def _icon_window():
    return _icon_button().window()


_classes = {}


def _mac_panel_class():
    import AppKit
    import objc
    if not _classes:
        class SidestepPanel(AppKit.NSPanel):
            def canBecomeKeyWindow(self):  # without a frame the answer would be no
                return True

            def performKeyEquivalent_(self, event):
                """Cmd+Q here ends Rybbon. Everywhere else it only closes the window."""
                keys = event.modifierFlags() & AppKit.NSEventModifierFlagDeviceIndependentFlagsMask
                if keys & ~AppKit.NSEventModifierFlagCapsLock == AppKit.NSEventModifierFlagCommand and event.charactersIgnoringModifiers().lower() == "q":
                    self.quit_app()
                    return True
                return objc.super(SidestepPanel, self).performKeyEquivalent_(event)

        _classes["panel"] = SidestepPanel
    return _classes["panel"]


class _Windows(Panel):
    def run(self, action):
        from System import Func, Type
        self.window.native.BeginInvoke(Func[Type](lambda: self._try(action)))

    def _try(self, action):
        try:
            action()
        except Exception as e:  # .NET would end the app
            print(f"Quick panel: {e!r}")

    def _make(self):
        import ctypes
        from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2
        from System import Uri
        from System.Drawing import ColorTranslator
        from System.Windows import Forms

        self.at = Forms.Cursor.Position  # on the icon that was clicked
        form = self.form = Forms.Form()
        form.Text = "Rybbon"
        form.FormBorderStyle = getattr(Forms.FormBorderStyle, "None")
        form.ShowInTaskbar = False
        form.StartPosition = Forms.FormStartPosition.Manual
        form.TopMost = True
        form.Opacity = 0  # until the page has drawn itself
        form.BackColor = ColorTranslator.FromHtml("#111215" if self.dark() else "#ECEEF0")
        view = self.view = WebView2()
        # Its own folder means its own browser process, which can end without that of the window.
        self.folder = tempfile.mkdtemp(prefix="sidestep-")
        properties = CoreWebView2CreationProperties()
        properties.UserDataFolder = self.folder
        view.CreationProperties = properties
        view.DefaultBackgroundColor = form.BackColor
        view.Dock = Forms.DockStyle.Fill
        form.Controls.Add(view)
        self._place(400)
        form.Show()
        round_corners = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(form.Handle.ToInt64()), 33, ctypes.byref(round_corners), 4)
        form.Activate()
        form.Deactivate += lambda sender, e: self._try(self._close)
        view.Source = Uri(self.url)

    def _place(self, height):
        import ctypes
        from System.Drawing import Rectangle
        from System.Windows import Forms
        scale = ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(self.form.Handle.ToInt64())) / 96
        width, height, gap = int(WIDTH * scale), int(height * scale), int(12 * scale)
        area = Forms.Screen.FromPoint(self.at).WorkingArea
        x = max(area.Left + gap, min(area.Right - gap - width, self.at.X - width // 2))
        low = self.at.Y > area.Top + area.Height // 2  # where the taskbar is
        self.form.Bounds = Rectangle(x, area.Bottom - gap - height if low else area.Top + gap, width, height)

    def _show(self):
        if self.form.Visible and self.form.Opacity == 1:
            self._place(self.height)
            return
        from System.Windows import Forms
        if not self.form.Visible:
            self.at = Forms.Cursor.Position
        self._place(self.height)
        self.form.Opacity = 1
        self.form.Show()
        self.form.Activate()

    def _where(self):
        from System.Windows import Forms
        return f"{self.form.Bounds} within {Forms.Screen.FromPoint(self.at).WorkingArea}"

    def _hide(self):
        self.form.Hide()

    def _drop(self):
        self.view.Dispose()
        self.form.Dispose()
        self.form = self.view = None
        folder = self.folder

        def clean():  # once its browser has ended
            time.sleep(3)
            shutil.rmtree(folder, ignore_errors=True)

        threading.Thread(target=clean, daemon=True).start()
