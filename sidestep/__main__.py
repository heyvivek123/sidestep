import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

from . import __version__, backends, panel, tray, window
from .config import Config, config_dir
from .engine import Engine

FREE_AFTER = 8  # seconds a window stays ready to reopen at once
WINDOWED = getattr(sys, "frozen", False) or sys.stderr is None


def fail(message):
    """Stop with a message, in a dialog when there is no console to print it on."""
    if WINDOWED and sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "Rybbon", 0x10)
    elif WINDOWED and sys.platform == "darwin":
        script = f"display alert \"Rybbon\" message {json.dumps(message)}"
        subprocess.run(["osascript", "-e", script])
    sys.exit(message)


def open_log():
    """Without a console there is nowhere to print, so write to a file instead."""
    if WINDOWED:
        sys.stdout = sys.stderr = open(
            config_dir() / "sidestep.log", "w", encoding="utf-8", buffering=1)


def take_lock(directory):
    """Hold a file lock for as long as we run. Returns None if another copy has it."""
    f = open(directory / "lock", "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def tell_running_copy(directory, command):
    """Ask the copy that is already running to do something."""
    try:
        url = (directory / "address").read_text("utf-8")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        opener.open(urllib.request.Request(url + command, data=b""), timeout=5).close()
        return True
    except (OSError, ValueError):
        return False


class App:
    def __init__(self, config):
        self.config = config
        self.window = self.panel = self.peek = self.second = None
        self.page = threading.Lock()  # held while the page is freed or restored
        self.page_freed = self.hidden = False
        self.free_timer = None
        self.quitting = False
        self.done = threading.Event()
        self.engine = Engine(config, backends.load())
        self.engine.start()
        self.server, self.url = window.serve(
            self.engine, self.show, self.hide, self.quit, self.choose_folder, self.choose_files, self.on_panel, self.on_watch)
        self.engine.updates.quit = self.quit
        self.engine.on_extend = lambda id_, on: threading.Thread(target=self.on_extend, args=(id_, on), daemon=True).start()
        self.engine.updates.hidden = lambda: self.hidden or not self.window
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        address = config.dir / "address"
        address.unlink(missing_ok=True)
        fd = os.open(address, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(self.url)

    def show(self):
        if not self.window:
            webbrowser.open(self.url)
            return
        if self.panel:
            self.panel.close()
        with self.page:
            self.hidden = False
            tray.in_dock(True)
            if self.page_freed:
                tray.restore_page(self.window, self.url)
                self.page_freed = False
            self.window.show()
            self.window.restore()

    def choose_folder(self):
        if not self.window:
            raise LookupError
        import webview
        chosen = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None

    def choose_files(self):
        """For the quick panel, which closes when the dialog opens."""
        if not self.window:
            return ()
        import webview
        self.panel.close()
        tray.to_front()
        self.window.events.shown.set()  # it may have been hidden from the start
        return self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True) or ()

    def on_panel(self, what="toggle"):
        """What the quick panel asks for, or a click on the icon."""
        if not self.panel:
            self.show()
        elif what == "toggle":
            self.panel.toggle()
        elif what == "close":
            self.panel.close()
        else:
            self.panel.set_height(what)

    def on_watch(self, id_, close=False):
        """Open the small window that shows another computer's screen, switch it to the whole screen and back, or close it."""
        if not self.window:
            return False
        with self.page:
            if not id_:
                if self.peek and close:
                    threading.Timer(0.05, self.peek.destroy).start()  # once its page has its answer
                elif self.peek:
                    tray.fill_screen(self.peek)
                return True
            if self.panel:
                self.panel.close()
            name, url = self.engine.name_of(id_), self.url + "peek?" + urllib.parse.urlencode({"id": id_})
            if self.peek:
                self.peek.set_title(name)
                self.peek.load_url(url)
                self.peek.restore()
                return True
            import webview
            width, height = 600, 460
            screen, scale = webview.screens[0], tray.screen_scale()
            self.peek = webview.create_window(
                name, url, width=width, height=height, min_size=(380, 300), on_top=True,
                x=int(screen.width / scale) - width - 24, y=int(screen.height / scale) - height - 72,
                background_color="#111215" if self.config["appearance"] == "dark" else "#ECEEF0")
            self.peek.events.closed += self._peek_closed
            print("Looking at another screen")
            return True

    def _peek_closed(self):
        self.peek = None

    def on_extend(self, id_, on):
        """Be one more screen of another computer: a window that covers everything, or no longer."""
        with self.page:
            if self.second:
                window, self.second = self.second, None
                window.destroy()
            if not on or not self.window or self.quitting:
                return
            import webview
            self.second = window = webview.create_window(
                self.engine.name_of(id_), self.url + "peek?" + urllib.parse.urlencode({"id": id_, "what": "display"}),
                frameless=True, easy_drag=False, on_top=True, fullscreen=sys.platform != "darwin", background_color="#000000")

            def closed():
                if self.second is window:
                    self.second = None
                    self.engine.loop.call_soon_threadsafe(self.engine.role.screen_closed, id_)

            window.events.closed += closed
            tray.cover_screen(window)
            print("Being a screen of another computer")

    def hide(self):
        """Close the window but keep running in the background."""
        if not self.window:
            return
        with self.page:
            self.window.hide()
            self.hidden = True
            tray.in_dock(False)
            self._free_soon()

    def _free_soon(self):
        if self.free_timer:
            self.free_timer.cancel()
        self.free_timer = threading.Timer(FREE_AFTER, self._free)
        self.free_timer.daemon = True
        self.free_timer.start()

    def _free(self):
        """The page needs far more memory than the rest of the app, so do without it."""
        with self.page:
            if self.quitting or self.page_freed or not self.hidden:
                return
            # The page may be the one reading the file, and on Windows both windows share a browser.
            if self.engine.transfers.busy() or self.peek or self.second:
                self._free_soon()
                return
            try:
                tray.free_page(self.window)
                self.page_freed = True
            except Exception as e:
                print(f"The window's memory could not be freed: {e!r}")

    def quit(self, terminating=False):
        """Close everything. terminating: macOS is about to end the process itself."""
        if self.quitting:
            return
        self.quitting = True
        if terminating:
            self.engine.stop()
            return
        self.done.set()
        if self.free_timer:
            self.free_timer.cancel()
        if self.panel:
            self.panel.close()  # or the menu bar of a Mac would go on waiting for it
        if self.window:
            # Off this thread, which may be the one that has to close the window.
            threading.Timer(0.05, self._destroy).start()

    def _destroy(self):
        for window in (self.peek, self.second):
            if window:
                window.destroy()
        self.window.destroy()

    def may_end(self, system):
        """macOS wants to end the app. Unless the whole system does, that only closes the window."""
        if system or self.quitting:
            self.quit(terminating=True)
            return True
        threading.Timer(0.05, self.hide).start()
        return False

    def _closing(self):
        if self.quitting:
            return True
        threading.Timer(0.05, self.hide).start()
        return False

    def _loaded(self):  # the title bar exists only from here on
        self.engine.on_appearance = lambda mode: tray.set_appearance(self.window, mode)
        self.engine.on_appearance(self.config["appearance"])

    def run_window(self, hidden):
        import webview

        self.hidden = hidden
        self.window = webview.create_window(
            "Rybbon", self.url, width=1280, height=800, min_size=(420, 560), hidden=hidden,
            background_color="#111215" if self.config["appearance"] == "dark" else "#ECEEF0")
        self.window.events.closing += self._closing
        self.window.events.loaded += self._loaded
        remove = []

        def started():
            self.panel = panel.make(self.window, self.url + "quick", lambda: self.config["appearance"] == "dark", self.quit)
            remove.append(tray.install(
                self.show, self.on_panel, self.engine.bring_back, self.quit, self.may_end))
            if hidden:
                tray.in_dock(False)
                self.window.events.loaded.wait(30)
                with self.page:
                    self._free_soon()

        webview.start(started)
        for action in filter(None, remove):
            action()

    def run(self, args):
        try:
            if sys.platform != "linux" and not args.browser and not args.no_window:
                try:
                    # macOS may want to be asked again after an update. That has to be seen.
                    blocked = self.config["role"] and self.engine.backend.problem()
                    self.run_window(args.hidden and not blocked)
                    return
                except Exception as e:  # no webview runtime: the browser works just as well
                    self.window = None
                    print(f"No native window available ({e!r}). Opening the browser instead.")
            print(self.url, flush=True)
            if not args.no_window and not args.hidden:
                webbrowser.open(self.url)
            while not self.done.wait(1):
                pass
        except KeyboardInterrupt:
            pass
        finally:
            self.engine.stop()
            self.server.shutdown()


def main():
    sys.setswitchinterval(0.001)  # so that the mouse never waits long for other work
    parser = argparse.ArgumentParser(
        prog="sidestep", description="One mouse and keyboard for all your computers.")
    parser.add_argument("--hidden", action="store_true", help="start in the background")
    parser.add_argument("--quit", action="store_true", help="stop the running copy")
    parser.add_argument("--browser", action="store_true", help="open in the web browser instead of a window")
    parser.add_argument("--no-window", action="store_true", help="only print the window's address")
    parser.add_argument("--install-display", action="store_true", help=argparse.SUPPRESS)  # as an administrator, on Windows
    parser.add_argument("--remove-display", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--install-cable", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=__version__)
    args, _ = parser.parse_known_args()  # macOS can add arguments of its own

    if args.install_display or args.remove_display:
        from .backends import windisplay
        try:
            windisplay.install() if args.install_display else windisplay.remove()
        except Exception as e:
            fail(f"The extra screen could not be {'installed' if args.install_display else 'removed'}: {e}")
        return

    if args.install_cable:
        from .backends import wincable
        try:
            wincable.install()
        except Exception as e:
            fail(f"VB-CABLE could not be installed: {e}")
        return

    config = Config()
    lock = take_lock(config.dir)
    if args.quit:
        if not lock:
            tell_running_copy(config.dir, "quit")
            for _ in range(50):
                if take_lock(config.dir):
                    break
                time.sleep(0.1)
        return
    if not lock:
        if not tell_running_copy(config.dir, "show"):
            fail("Rybbon is already running. Quit it first, then try again.")
        return
    open_log()
    try:
        app = App(config)
    except Exception as e:
        fail(f"Rybbon could not start: {e}")
    app.run(args)


if __name__ == "__main__":
    main()
