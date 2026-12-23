"""Platform input and clipboard access.

A backend offers:
  screen() -> (x, y, width, height)     bounds of the whole desktop
  cursor() -> (x, y), warp(x, y), buttons_down()
  grab(emit) -> bool, ungrab()          divert local input to emit(kind, *args)
  move(x, y), button(name, down), scroll(dx, dy), key(name, down)
  clipboard_token()                     changes whenever the clipboard does
  get_clipboard() -> str | None, set_clipboard(text)
  get_image() -> png bytes | None, set_image(png)
  clipboard_is_secret()                 marked private by a password manager
  problem() -> str | None               something the user must fix
  fix_problem()                         optional: opens the place to fix it
  keep_awake(on)                        hold off sleep; always call from the same thread
  full_screen()                         whether a game or video fills the screen
  battery()                             {"percent", "charging"}, or None without one
  locked() -> bool, lock()              the lock screen
  watch_shortcuts(emit) -> stop()       emit(digit) when Ctrl+Alt+digit is pressed here
  autorepeats                           whether held injected keys repeat themselves

emit is called from another thread with ("motion", dx, dy), ("button", name, down),
("scroll", dx, dy) in 1/120 notch units, or ("key", name, down).
"""

import sys


def load():
    if sys.platform == "win32":
        from .windows import WindowsBackend as Backend
    elif sys.platform == "darwin":
        from .macos import MacBackend as Backend
    else:
        from .x11 import X11Backend as Backend
    return Backend()
