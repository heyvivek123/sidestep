import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from . import __version__, backends, tray, window
from .config import Config, config_dir
from .engine import Engine

WINDOWED = getattr(sys, "frozen", False) or sys.stderr is None


def fail(message):
    """Stop with a message, in a dialog when there is no console to print it on."""
    if WINDOWED and sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "Sidestep", 0x10)
    elif WINDOWED and sys.platform == "darwin":
        script = f"display alert \"Sidestep\" message {json.dumps(message)}"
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
        self.window = None
        self.quitting = False
        self.done = threading.Event()
        self.engine = Engine(config, backends.load())
        self.engine.start()
        self.server, self.url = window.serve(self.engine, self.show, self.quit)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        address = config.dir / "address"
        address.unlink(missing_ok=True)
        fd = os.open(address, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(self.url)

    def show(self):
        if self.window:
            self.window.show()
            self.window.restore()
        else:
            webbrowser.open(self.url)

    def quit(self, terminating=False):
        """Close everything. terminating: macOS is about to end the process itself."""
        if self.quitting:
            return
        self.quitting = True
        if terminating:
            self.engine.stop()
            return
        self.done.set()
        if self.window:
            # Off this thread, which may be the one that has to close the window.
            threading.Timer(0.05, self.window.destroy).start()

    def _closing(self):
        if self.quitting:
            return True
        threading.Timer(0.05, self.window.hide).start()
        return False  # keep running in the background

    def _loaded(self):  # the title bar exists only from here on
        self.engine.on_appearance = lambda mode: tray.set_appearance(self.window, mode)
        self.engine.on_appearance(self.config["appearance"])

    def run_window(self, hidden):
        import webview

        self.window = webview.create_window(
            "Sidestep", self.url, width=1180, height=780, min_size=(420, 560), hidden=hidden,
            background_color="#111215" if self.config["appearance"] == "dark" else "#ECEEF0")
        self.window.events.closing += self._closing
        self.window.events.loaded += self._loaded
        remove = []

        def started():
            remove.append(tray.install(
                self.show, lambda: self.engine.do_if_host("switch"), self.quit))

        webview.start(started)
        for action in filter(None, remove):
            action()

    def run(self, args):
        try:
            if sys.platform != "linux" and not args.browser and not args.no_window:
                try:
                    self.run_window(args.hidden)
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
    parser = argparse.ArgumentParser(
        prog="sidestep", description="One mouse and keyboard for all your computers.")
    parser.add_argument("--hidden", action="store_true", help="start in the background")
    parser.add_argument("--quit", action="store_true", help="stop the running copy")
    parser.add_argument("--browser", action="store_true", help="open in the web browser instead of a window")
    parser.add_argument("--no-window", action="store_true", help="only print the window's address")
    parser.add_argument("--version", action="version", version=__version__)
    args, _ = parser.parse_known_args()  # macOS can add arguments of its own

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
            fail("Sidestep is already running. Quit it first, then try again.")
        return
    open_log()
    try:
        app = App(config)
    except Exception as e:
        fail(f"Sidestep could not start: {e}")
    app.run(args)


if __name__ == "__main__":
    main()
