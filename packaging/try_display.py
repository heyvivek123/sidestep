"""Install the extra screen for Windows, use it as Rybbon does, and take it off again. Needs an administrator."""

import ctypes
import subprocess
import sys
import time

from sidestep.backends import windisplay as display
from sidestep.backends.windows import WindowsBackend


def wait(for_, what, seconds=8):
    end = time.monotonic() + seconds
    while not (found := for_()):
        assert time.monotonic() < end, what
        time.sleep(.1)
    return found


def show(note):
    print(f"\n{note}", flush=True)
    for d in display._displays():
        print(f"  {d.name} {d.label!r} {d.id!r} flags {d.flags:#x} {display._place(d.name)}", flush=True)


def film(area):
    """Pictures of the extra screen while a window moves on it."""
    from sidestep.backends.winscreen import Camera
    moving = subprocess.Popen([sys.executable, "-c", f"""
import tkinter, time
root = tkinter.Tk(); root.overrideredirect(True); root.attributes('-topmost', True); root.attributes('-alpha', .9)
root.geometry('400x300+{area[0] + 100}+{area[1] + 100}')
label = tkinter.Label(root, font=('Arial', 60), bg='#1c8f5f', fg='white'); label.pack(fill='both', expand=True)
def step(n=0):
    label['text'] = n
    root.geometry('400x300+%d+{area[1] + 100}' % ({area[0]} + 100 + n * 7 % 800)); root.after(10, step, n + 1)
step(); root.mainloop()
"""])
    time.sleep(2)
    from sidestep.backends import winscreen, winvideo
    begun = time.perf_counter()
    for _ in range(20):
        display.area()
    print(f"Looking where it is: {(time.perf_counter() - begun) * 50:.1f} ms")
    screen, got, begun = winscreen._Duplication(area), 0, time.monotonic()
    while time.monotonic() - begun < 3:
        got += screen.grab(.5)
    print(f"It belongs to {screen.chip}, and changes {got / 3:.0f} times a second")
    winvideo._start()
    for hardware, chip in ((True, screen.chip[1]), (True, None), (False, None)):
        found = winvideo._encoders("h264", hardware, chip)
        print(f"Encoders, {'graphics chip' if hardware else 'any'}{', only this one' if chip else ''}: {len(found)}")
        for one in found:
            one.free()
    screen.close()
    copies = winscreen._Copies(area)
    for name, what in (("copying", lambda: copies._copy(copies._maps[1][0])),
                       ("comparing", lambda: winscreen.library("msvcrt").memcmp(copies._maps[1][1], copies._maps[1][1], copies._bytes))):
        times = []
        for _ in range(40):
            begun = time.perf_counter()
            what()
            times.append((time.perf_counter() - begun) * 1000)
        print(f"{name}: {sorted(times)[20]:.1f} ms, at most {max(times):.1f}")
    copies.grab(0)
    begun, got = time.monotonic(), 0
    while time.monotonic() - begun < 2:
        got += copies.grab(.5)
    print(f"Copied, it changes {got / 2:.0f} times a second")
    copies.close()
    quick = winscreen._Duplication

    def refused(area):
        raise winscreen.Failed("only to try the other way", 0x887A0004)

    for video, copied in (((), False), (("h264",), False), (("h264",), True)):
        winscreen._Duplication = refused if copied else quick
        camera = Camera(2560, (area[0] + 10, area[1] + 10), video)
        winscreen._Duplication = quick
        assert camera.area == area and bool(camera._why) == copied, (camera.area, area, camera._why)
        if copied:  # see-through windows have to be on it as well
            assert camera._from.grab(1)
            camera._from.picture(2560) and open("copied.jpg", "wb").write(camera._from.picture(2560))
        begun, got, size = time.monotonic(), 0, 0
        while time.monotonic() - begun < 4:
            if data := camera.take(.5):
                got += 1
                size += len(data) if isinstance(data, bytes) else sum(len(p.data) if hasattr(p, "data") else 0 for p in data)
                if isinstance(data, bytes):
                    open("display.jpg", "wb").write(data)
        print(f"{'video' if video else 'pictures'}: {got / 4:.0f} a second, {size / 1000:.0f} kB, {'copied' if copied else 'by duplication'}", flush=True)
        camera.close()
        assert got > 8
    moving.terminate()


def main():
    backend = WindowsBackend()
    before = backend.screen()
    show("Before")
    assert not display.installed()
    display.remove()  # nothing to remove, and nothing said
    begun = time.monotonic()
    display.install()
    print(f"Installed in {time.monotonic() - begun:.1f} s, by us: {display.by_us()}")
    show("Installed")
    assert display.installed() and display.by_us() and not display.area()
    assert backend.screen() == before, (backend.screen(), before)
    for side, size in (("right", (2560, 1600)), ("left", (1470, 956)), ("up", (1920, 1080)), ("right", (2560, 1600))):
        begun = time.monotonic()
        area = display.turn_on(size, side, 1.75 if side == "right" else None)
        print(f"On, {side}: {area} in {time.monotonic() - begun:.2f} s; the desktop is {backend.screen()}")
        assert area[2:] == display.nearest(size)
        backend.warp(area[0] + 50, area[1] + 60)
        time.sleep(.2)
        assert backend.cursor() == (area[0] + 50, area[1] + 60), backend.cursor()
        if side == "right" and size[0] == 2560:
            show("On")
            asked = display._header(-3, display._path(), 3)
            display._user().DisplayConfigGetDeviceInfo(asked)
            least, now, _ = display.struct.unpack("<3i", bytes(asked)[20:])
            print(f"Scale {display.SCALES[now - least]} %")
            assert display.SCALES[now - least] == 175
            film(area)
        begun = time.monotonic()
        display.turn_off()
        wait(lambda: backend.screen() == before, "the desktop is not as before")
        print(f"Off in {time.monotonic() - begun:.2f} s; the cursor is at {backend.cursor()}")
    display.remove()
    show("Removed")
    assert not display.installed() and not display.by_us() and not display.FOLDER.exists()
    assert backend.screen() == before


if __name__ == "__main__":
    main()
