# Rybbon

One mouse and keyboard for all your computers. Move the cursor off the edge of one
screen and it carries on to the next computer. Copied text follows you.

It was called Sidestep up to version 0.13. An installed copy updates itself to the new name and keeps its settings, computers and permissions.

## Install

| System | How |
| --- | --- |
| macOS 11 or newer | Open the `.dmg` and drag Rybbon into Applications. |
| Windows 10/11 | Run `Rybbon-Setup.exe`. No administrator rights needed. |
| Linux (X11) | Run `run.sh` from this folder. Needs Python 3.11 or newer and `xclip`. |

The apps are not signed with a paid developer certificate, so each system asks once:

- **macOS:** open Rybbon, dismiss the warning, then choose **Open Anyway** under System Settings,
  Privacy & Security. Next, switch on Rybbon under Privacy & Security, Accessibility, and reopen it.
  macOS 27 calls that list **Device Control and Data Access**, and 27.3 **System & App Protection Override**.
  If the switch is on but macOS still blocks Rybbon, remove its entry from the list and add it again.
- **Windows:** choose **More info**, **Run anyway**. Allow private networks when the firewall asks.

Every computer needs the same version of Rybbon. The installed app looks for a new one on GitHub once a day
and installs it on all connected computers once none of them has been in use for five minutes. Turn off **Update automatically** under
**Settings** to press **Update now** yourself instead. A Mac may ask for its permission again after an update.

## Use

1. On the computer with the mouse and keyboard, choose **It has my mouse and keyboard**, then **Add computer**.
2. On the other computer, choose **I want to control it from another computer** and enter the code.
3. Drag the computers in the window to match your desk.

The window is the same on every computer, and a change made on one shows on the others.

Closing the window, also with Cmd+Q, keeps Rybbon running in the menu bar (macOS) or notification area (Windows).
Click its icon there for the **quick panel**: move the cursor to a computer, switch sound and microphone, send files,
lock the cursor and see the battery. Right-click the icon to quit. Turn on **Start when I log in** under **Settings** to never think about it again.

**Send files and folders** by dropping them on a computer in the window, or from the **Files** page.
They arrive in Downloads. Copied text and images can be pasted on any connected computer.

The clipboard button next to **Settings** opens **Copied**, the last things you copied on any of them. The list is kept in
memory only and is empty again when Rybbon closes. It leaves out what password managers mark as private.

**Scenes** set where sound and the microphone go in one press, from their own page or the quick panel. Point at one to
edit it, or add a new one, which starts with the sound as it is set now. Turning a scene off brings back what was there before.

**A light runs along the side** of the screen where the cursor crosses, in the colours of the computer it goes to. It stays off
over full screen games and videos, and can be turned off with **Edge light** under **Settings**.

**Low power mode** under **Settings** stops everything that moves on that computer: animations, the edge light and live
graphs. It also looks for changes less often, and sends fewer pictures of its screen and camera. The **Low power** tab turns it
on by itself on low battery or on a schedule. Turning it off by hand holds until the reason has passed.

**Listen to one computer on another** from the **Sound** page: choose where it plays and where you hear it.
The first computer goes quiet meanwhile, unless you keep it playing there too. Sharing a Mac's sound needs
macOS 14.2 or newer and asks for permission once.

**Follow my earphones** does that by itself: the sound of the other computer moves to the one you plug your earphones into,
and goes back to how it was when you take them out. A choice made by hand, or a scene, stays until they next move. It goes by what
the system says is plugged in, wired or Bluetooth. Many PCs call earphones speakers.
When none are found, choose yours once under **My earphones**. That works when the device goes away as you unplug them.

**Use one computer's microphone on another** from the same page. The computer that uses it needs a free virtual
cable, because programs only accept a microphone from a driver: [VB-CABLE](https://vb-audio.com/Cable/) on
Windows, [BlackHole](https://existential.audio/blackhole/) on a Mac. **Automatic** uses
whichever microphone that computer has selected; pick one by name to always use it. Then choose **CABLE Output** or **BlackHole**
as the microphone in your call or recording program.

**See the screen of another computer** with **See screen** on the desk or in the quick panel. It opens in a small
window that stays in front and can fill the screen. It is sent as video, at up to 60 pictures a second, and the window
says how many arrive and how old they are. A Mac has to allow it once, under **Screen & System Audio Recording**.
Under **Settings**, each computer can keep its screen to itself.

**Use a Mac's camera on a Windows PC** from the **Camera** page. Then choose **Rybbon Camera** in your call or recording
program. The Mac asks for permission once. Its camera is only on while a program on the PC uses it, and the two balls on
the page join while it does. There is nothing else to install.

**Ctrl+Alt+Esc** always brings the mouse and keyboard back (Ctrl+Option+Esc on a Mac keyboard).
Ctrl+Alt+1 is the computer with the mouse and keyboard, 2 and up are the others, and 0 locks the cursor where it is.
These are left out on keyboards where AltGr types something with that digit.

## Limits in this version

- Linux on Wayland is not supported; use an X11 session.
- Copy and paste covers text up to 1 MB and images up to 64 MB. Send files from the window instead.
- Sound goes one way at a time, plus one microphone. It cannot be shared from or to Linux.
- The camera works from a Mac to a Windows PC only: macOS accepts such a camera only from apps signed with a paid Apple
  developer account. The Camera app of Windows, and 32-bit programs, do not list it.
- A folder can hold up to 20,000 files. Links and file permissions inside it are not kept, so compress Mac apps first.
- Keeping computers awake, and noticing that this one was locked, do not work on Linux yet.
- Each computer applies its own keyboard layout, so set the same one everywhere.
- On Windows, windows running as administrator ignore input unless Rybbon also runs as administrator.
  The login screen and permission prompts cannot be controlled.
- Several monitors on one computer are treated as one large screen.

## Security

All traffic is encrypted with TLS 1.3. Pairing uses SPAKE2, so the 6-digit code cannot be
read or guessed offline, and it stops working after five wrong tries. After pairing, each
computer only accepts the exact computer it paired with. A paired computer can change the desk
and the shared settings of the main one, and can add or remove computers there, so only pair your own. Rybbon uses TCP port 24850, and
UDP port 24851 to find computers on the local network. There is no cloud service.

Settings and pairing keys are stored in `%APPDATA%\Sidestep`,
`~/Library/Application Support/Sidestep` or `~/.config/sidestep`.

## Code

| File | Purpose |
| --- | --- |
| `sidestep/engine.py` | Host and guest logic: edges, layout, pairing, clipboard |
| `sidestep/backends/` | Input capture and injection for each system |
| `sidestep/protocol.py`, `security.py` | Messages, encryption and identity |
| `sidestep/transfers.py` | Files and clipboard images, on a connection of their own |
| `sidestep/sound.py`, `audio.py` | Carrying sound between computers; recording and playing it |
| `sidestep/scenes.py`, `light.py` | Scenes; the light at the edge of the screen |
| `sidestep/screens.py`, `webcam.py` | Seeing the screen of another computer; using its camera |
| `sidestep/ui/graphs.js` | The live graphs, and what the balls of colour hear |
| `sidestep/ui/orbs.js` | The balls of colour on the Sound page, which move with the sound, and on the Scenes page |
| `sidestep/ui/` | The window, in plain HTML, CSS and JavaScript. The typeface is Urbanist (SIL Open Font License) |
| `packaging/` | Icon, app and installer recipes, and tests of the built app and the camera |

The camera that programs on Windows see is built from [Softcam](https://github.com/tshino/softcam) (MIT licence) by
`packaging/build_camera.py`.

The front page of the website runs the real window with made-up computers (`docs/demo/demo.js`). After a change to
`sidestep/ui/`, run `python packaging/website.py` to bring it over. The rules for colours, sizes and words are in [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md).

Run the tests on Linux with `pip install -e .[test]` and `pytest`. They need `xvfb xdotool xclip xterm`.

Every push to `main` builds and tests the apps on GitHub. Pushing a tag such as `v0.2.0` publishes them as a release.
