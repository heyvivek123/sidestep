"""Does a page rest while its window is minimised? For Windows, where it does so only when told."""

import time

import webview

from sidestep import tray


def main(window):
    def hidden(wanted):
        """Whether the page thinks nobody sees it, once that is so or two seconds have passed."""
        end = time.time() + 2
        while (now := window.evaluate_js("document.hidden")) != wanted and time.time() < end:
            time.sleep(.1)
        return now

    try:
        window.events.loaded.wait(20)
        found = [hidden(False)]
        window.minimize()
        found.append(hidden(True))
        window.restore()
        print("untold: open, minimised:", found)
        tray.sleep_when_minimised(window)
        for _ in range(2):
            window.minimize()
            found.append(hidden(True))
            window.restore()
            found.append(hidden(False))
        print("told: minimised, open, twice:", found[2:], flush=True)
        good.append(found[2:] == [True, False] * 2)
    finally:
        window.destroy()


good = []
webview.start(main, webview.create_window("Rybbon", html="<p>Hello"))
assert good == [True], "a page did not notice that its window was minimised"
print("A minimised window rests")
