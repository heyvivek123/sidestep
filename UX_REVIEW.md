# UX and UI review of the website and the app

Reviewed on branch `ux-review`, starting from `0aa9b40` (version 0.12.0).

## What Sidestep is

One mouse and keyboard for the computers on a desk. The cursor carries on from one screen to the next, and copied text,
files, sound, a microphone, a camera and a view of the other screen come along, directly over the local network.

- **For:** people with two or more computers on one desk, typically a Mac beside a Windows PC.
- **Key actions in the app:** choose what this computer does; add a computer with a 6-digit code; move the cursor over and
  back; send files; share sound, the microphone or the camera.
- **Key actions on the website:** see what it does; download the right file; get past the warnings of the system; connect
  the two computers with the guide.
- *Assumption:* most people install it at home, on their own computers.
- *Assumption:* the website is also read on phones, but the app never runs on one. Its window goes down to 420 by 560.

## How it was checked

- **App:** three to five real engines on Linux, with the real window in Chromium at 420 × 560, 900 × 700 and 1440 × 900,
  as the main computer and as the other one, connected, alone and before the first start. Light and dark.
- **Website:** all three pages at 375, 768 and 1440 px, light and dark.
- **Accessibility:** axe-core on every screen, the contrast of words on gradients measured on the drawn pixels, sizes of
  what can be pressed, Tab order, and text at 200 %.
- **Not possible here:** the installed app on a Mac and on Windows (WKWebView and WebView2), and screen readers. The menu
  bar and notification area were reviewed from the code.

**Before any change:** 108 tests pass and 9 are skipped, which need Windows or macOS. All scripts parse. The project has no
linter and no front-end build; the apps are built by GitHub Actions.

## Issues

| ID | Platform | Screen and file | Issue | User impact | Fix | Severity | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| UX-01 | App | Every gradient tile, `app.css` | White words on pale gradients reach 1.6 to 2.4 : 1 (green, amber, coral, meadow) and 2.2 to 4 : 1 on the others; 4.5 is needed | Names of computers, scenes and choices cannot be read by people with low vision, or by anyone in a bright room | Dark words on the four pale gradients, which reach 4.5 : 1. White words stay on the four deep ones without a shadow, at 2.8 to 4.3 : 1. The gradients stay as they are | Critical | Fixed on the pale four. Accepted on the deep four, see D-04 |
| UX-02 | App | All pages in a narrow window, `app.css`, `app.js` | The list of computers and the status come before the page. Its title starts at 504 of 560 px | Choosing Files, Sound or Settings seems to do nothing | On a narrow window the page comes right after the tabs; computers and status follow it | High | Fixed |
| UX-03 | App | Everywhere, `app.css` | Grey text at 3.3 : 1, badges and keys at 4.15 : 1, tabs that are not selected at 1.98 : 1 | Explanations, states and the main navigation are hard to read | One grey for text (5 : 1 or better), a darker one for tabs (3 : 1, large text) | High | Fixed |
| UX-04 | App | Files, Sound, Camera, Scenes, `app.js` | With nothing connected they say "Connect a computer first" with no way to do so, also when a known computer is only switched off | Dead ends in the first minutes of use, and wrong advice later | One empty state for all, which names the computer that is offline, or has the button that adds one | High | Fixed |
| UX-05 | App | Whole window, `app.js` | When Sidestep stops, one small line in the status says so and the rest looks alive | People press buttons that can do nothing | The notice at the top of the page says it, and the controls rest until it is back | High | Fixed |
| UX-06 | Website | Hero cards and tiles, `site.css` | White words on gradients: "Cursor lock" 1.7 : 1, "What you share stays on your network" 2 : 1 on a phone, "Apple silicon, macOS 11 or newer" 3.4 : 1 | The promise about privacy and the supported versions are hard to read | The gradient is placed so that its deep part is behind the words: about 3 to 4 : 1. No shadow | High | Better. Accepted below 4.5 : 1, see D-04 |
| UX-07 | App | Connect to your main computer, `app.js` | An error does not say which field and does not go there; the one computer that was found must still be picked by hand | An extra step and lost time in the action everything depends on | Fill in the address when exactly one computer is found; mark the field with the error and put the cursor in it | High | Fixed |
| UX-08 | App | Desk in a small window, `app.js` | The zoom control covers the name and state of a computer | The state of a computer cannot be read | Keep a strip free for it | Medium | Fixed |
| UX-09 | App | Settings, `index.html` | "Change role": nothing in the app calls it a role or says what it is now | People cannot tell what the button does | A row "Mouse and keyboard" that says what this computer does now, with a button "Change" | Medium | Fixed |
| UX-10 | App | Desk, small window, quick panel | The cursor is moved by "Switch to it now", "Go there", "Come back", "Return to…", "Bring cursor back" | Each place has to be learned again | "Move cursor there" and "Bring cursor back" everywhere | Medium | Fixed |
| UX-11 | App, website | Panel, main computer, `engine.py` | The same action is "Remove computer" on one computer and "Forget computer" on the other | Doubt whether they differ | "Remove computer" everywhere | Medium | Fixed |
| UX-12 | App | Settings and quick panel | No page heading for screen readers; the heading is used as a list of tabs | Hard to find one's way without seeing the page | A real heading, and the tabs beside it | Medium | Fixed |
| UX-13 | App | Status, `app.js` | "Press Ctrl+Alt+Esc" also when the keyboard is a Mac's, where the key is Option | The one shortcut that matters in trouble looks wrong | The keys of the main computer, as Settings shows them | Medium | Fixed |
| UX-14 | Website | Front page on a phone, `index.html` | Pictures of a wide window at 300 px: the text in them is 3 px tall | The features cannot be seen on a phone | Pictures of the narrow window on phones | Medium | Fixed |
| UX-15 | Website | Download on a phone or tablet, `site.js` | The buttons hand out a file that a phone cannot open, and nothing says so | Dead end | A line that says to open this page on the Mac or PC, with a button that shares the link | Medium | Fixed |
| UX-16 | Website | Front page up to 1020 px, `home.js` | The names of the five pages are buttons that do nothing there, and still take focus | Keyboard users press them in vain | Plain headings there | Medium | Fixed |
| UX-17 | App | All pages, `app.js` | A page opens as far down as the last one was scrolled | The title and first controls are missed | Start at the top | Medium | Fixed |
| UX-18 | App | Sound, Scenes, Settings | "Play the sound there", "Share the microphone", "Share the camera"; "Together" as a heading; a page "Files" titled "Send files" | More to work out than needed | "Share the sound", "With your other computers", "Files" | Medium | Fixed |
| UX-19 | Website | Header at 561 to 800 px, `site.css` | The switch for dark mode touches the Download button | Looks broken, easy to press the wrong one | Keep the space | Low | Fixed |
| UX-20 | App | Gradient picker, `app.css` | 23 px targets, 24 are needed | Easy to miss | 24 px or more | Low | Fixed |
| UX-21 | App | Messages, `common.js` | A long error disappears after 6 seconds | Too short to read and act on | Stays longer the longer it is | Low | Fixed |
| UX-22 | App | List of computers | "Online" in the list, "Connected" everywhere else | Two words for one state | "Connected" | Low | Fixed |
| UX-23 | Website | See the other screen, 561 to 1020 px | A large empty space between the words and the picture | Looks unfinished | The picture fills it | Low | Fixed |
| UX-24 | App, website | Graphs, `graphs.js` | The green line reaches 2.4 : 1 on white, 3 is needed | Hard to see | The darker green that the graph already uses for its end point | Low | Fixed |
| UX-25 | Website, README | Guide and README | They name things differently from the app: "the clipboard button", "Start Sidestep when I log in" | Things are not found | The names that the app shows | Low | Fixed |

## Consistency

Counted in the code with one script (`python`, colours in canvas and illustrations included), before and after:

| Unique values | App before | App after | Website before | Website after | Together before | Together after |
| --- | --- | --- | --- | --- | --- | --- |
| Colours outside gradients | 51 | 40 | 40 | 45 | 75 | 52 |
| Colours in rules that do not come from a token | 18 | 2 | 12 | 2 | 24 | 2 |
| Font sizes | 13 | 8 | 21 | 8 | 29 | 9 |
| Font weights | 4 | 4 | 4 | 4 | 4 | 4 |
| Spacing values | 23 | 14 | 44 | 32 | 54 | 37 |
| Corner radii | 18 | 7 | 12 | 7 | 24 | 8 |
| Shadows | 11 | 12 | 9 | 6 | 19 | 15 |
| Heights of buttons and fields | 8 | 5 | 6 | 1 | 12 | 5 |
| Looks of a button, measured on the pages | 14 | 12 | 7 | 4 | 21 | 16 |
The website now loads the tokens of the app, so after the change each column includes them. A size that is named by a token counts
once, although the app and the website give most text tokens values of their own: 14 values of font size in all.

| ID | Element | Website | Software | Variations found | Standard to use | Files to change | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C-01 | Colour tokens | Own copy in `site.css` | `app.css` | Grey text `#5f6773`, `#6b7280`, `#7b828d`; three values of `--pill`; hover of dark buttons two ways | One file, `shared.css`, used by both. Grey text `#5f6773`, the most readable | `shared.css`, `app.css`, `site.css`, `website.py`, `window.py` | Fixed |
| C-02 | Gradients | `.sunset`, `.teal`, a pink and a coral of its own | All eight | Two copies of two, two that nearly match | The eight of the app, once | `shared.css`, both | Fixed |
| C-03 | Text sizes | 21, most of them fluid | 13 | 11 / 11.5 / 12, 13 / 14 / 15, 15 / 16, 16 / 17 / 18 / 19, 24 / 26 | The same eight names in both; larger values on the website, which is read from further away and scrolled | Both | Fixed |
| C-04 | Corner radii | 7 to 56 px | 3 to 34 px | Cards 29, 30, 32, 33, 40; inner boxes 14 to 26 | 8, 18, 25, 33 and full | Both | Fixed |
| C-05 | Spacing | 44 | 23 | 5 / 6 / 7 / 9 / 10 / 11, 13 to 15, 17 to 19 | Steps of 4: 4, 8, 12, 16, 20, 24, 32, 48, 64, 96 | Both | Fixed |
| C-06 | Buttons | `.button` 40, 44, 48, 50, 56 px high; text 15, 16, 17, 19 | 32, 36, 38, 39, 44 px | Two sets of rules for the same dark and white button | One set of rules. 40 px in the app, 48 on the website for fingers; 32 only inside the zoom control | Both | Fixed |
| C-07 | Shadows | 6 soft ones | 2 soft ones | Every floating thing has its own | Two: small for what floats, large for windows | Both | Fixed |
| C-08 | Focus ring | 3 px away | 2 px away | Two distances | 2 px, 2 px away | `shared.css` | Fixed |
| C-09 | Keys (`kbd`) | 7 px corners, sized by the text | 8 px corners, 12 px | Two copies | One rule | `shared.css` | Fixed |
| C-10 | Badges | `.state` 14 px, `lit` | `.badge` 11 / 11.5 px, `on` | Two components, two weights | `.badge` and `.badge.on` in both | Both | Fixed |
| C-11 | Name of the product | 25 px, weight 500 | 19 px, weight 600 | Two weights, two spacings | Weight 600 with the spacing of the app | Both | Fixed |
| C-12 | Name tag of a computer | Radius 20, own shadow | Radius 14, own shadow | Two looks of one thing | One radius, one shadow | Both | Fixed |
| C-13 | Panel at the side | – | A border that no other card has | `--edge` used once | No border | `app.css` | Fixed |
| C-14 | Empty states | – | Three ways of building one | Text in a card, bare text, tile | One component | `app.js`, `index.html` | Fixed |
| C-15 | Shortcuts in text | "Ctrl Alt Esc" | "Ctrl+Alt+Esc" | Two spellings | "Ctrl+Alt+Esc" in sentences, separate keys in tables | `index.html` | Fixed |

### Differences that stay, and why

| Difference | Reason |
| --- | --- |
| Text and buttons are larger on the website | It is read on phones and from further away. The app is a dense tool whose sizes come from its Figma file |
| Tabs in the app are large words, the website has ordinary links | The tabs are the signature of the app (Figma). A header with links is what people expect of a website |
| Dark mode is a switch on the website and a list in the app | The app has a third choice, to follow the system |
| "24 December 2026" on the website, "24 Dec" in the app | A sentence has room for the month; the list of copied things does not |
| Units and keys follow the system (Option or Alt) | Platform convention |
| Colours inside the drawn 3D computers | They are pictures of metal, glass and keys, not interface |

## Needs decision

| ID | Question | Recommendation |
| --- | --- | --- |
| D-01 | The explanations in the app are 12 px, as in Figma. 13 px would be easier to read | Try 13 px in the next version; it needs a change of the Figma file as well |
| D-02 | On a phone the header of the website shows only Guide and Download. GitHub and Features are in the footer or left out | Leave it: a menu button for two links adds a step |
| D-04 | White words on the ember, pink, sunset and teal gradients stay below 4.5 : 1. A shade behind them fixes that and was tried, but it spoils the gradients | Decided by the owner on 24 December 2026: no shadows behind words on gradients. The names on them are also in the list of computers, in dark letters |
| D-03 | Quit Sidestep stops everything on both computers without asking | Ask once when another computer is connected. It changes a flow, so it was left as it is |

## After the changes

- **Tests:** 108 passed and 9 skipped, as before. No test was removed or made weaker; one now reads the gradients from `shared.css`.
- **axe-core:** nothing found in either product. It cannot judge words on gradients. Measured on the pixels, those stay below 4.5 : 1 on
  the four deep gradients (D-04).
- **Small window:** the title of a page starts at 124 px instead of 504.
- **Not verified:** the installed app on a Mac and on Windows, and screen readers. Everything was checked in Chromium on Linux.
