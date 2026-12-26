# Design system

The app and the website share one look. Both load the same file, so a change there changes both.

| File | What it holds |
| --- | --- |
| `sidestep/ui/shared.css` | Colours, space, corners, shadows, motion, gradients, buttons, badges, keys, focus ring |
| `sidestep/ui/app.css` | Text sizes and height of buttons in the app, and its layout |
| `docs/site.css` | The same names with the values of the website, and its layout |
| `docs/demo/` | Copies of the app for the website. Never edit them: run `python packaging/website.py` after a change to `sidestep/ui` or `docs/`. It also marks every file with its version, so that no browser mixes old and new |

A value that is in one of the lists below is written as `var(--name)`, never as a number.

## Colour

| Token | Light | Dark | For |
| --- | --- | --- | --- |
| `--ground` | `#eceef0` | `#111215` | The page |
| `--card` | `#f7f8f9` | `#1a1c20` | Cards |
| `--raised` | `#fff` | `#282b31` | Boxes inside a card, fields, white buttons, what is selected |
| `--pill` | card at 80 % | card at 80 % | Rows that can be chosen |
| `--sunk` | `#e4e7ea` | `#34383f` | Tracks, computers that are offline |
| `--ink` | `#1a1d21` | `#f2f4f6` | Words |
| `--soft` | `#5f6773` | `#a3aab4` | Explanations, states and tabs that are not selected, 4.5 : 1 or better on every surface |
| `--faint` | `#7e8590` | `#6d747f` | Only the icons of pages that are not open |
| `--strong`, `--on-strong` | `#16181c`, `#fff` | `#f2f4f6`, `#16181c` | The main button and messages |
| `--danger` | `#b3263e` | `#ff8fa0` | Errors and removing |
| `--deep` | `#0f5c5c` | `#7fd1c4` | A live number |
| `--lime`, `--on-lime` | `#dcf72b`, `#1a1d21` | same | On, live, under way. Never for decoration, never as text |

Colour is never the only sign: a badge has a word, a switch has a position, an error has a sentence.

## Gradients

Sixteen, with the class `aura`. Eight are from the Figma file: `green ember pink amber sunset teal coral meadow`. Eight have
patches of colour that melt into each other: `lagoon dusk graphite violet garnet aurora citrus pine`.

- Each computer has its own, and it stands for that computer everywhere.
- Nothing lies over a gradient but words, centred where its colour is strongest.
- Words are white on all of them, as in the Figma file.
- **No shadow, glow or shade behind words, and none on the gradient.** That was tried and looks wrong. The cost is contrast: white
  reaches about 3 : 1 on `ember pink sunset`, 4 : 1 on `teal` and only about 2 : 1 on `green amber coral meadow`. So never put anything there that is said nowhere else.
- On the Sound, Scenes and Camera pages they are balls that drift (`orbs.js`). Every drum, note and syllable starts a swell that bends the colours like glass, makes them flare and carries them along. A press there does the same, from under the finger. Those of the scenes only drift, as they make no sound. Their colours are in `ORBS`, from top
  to bottom, then light and shade. Words stand under them, in `--ink`. They stop in low power mode, with reduced motion and out of sight.
- People can make their own (`maker.js`), kept as one line of text that `looks.py` describes. Put any gradient on something with `putOn()` in `orbs.js`, never with a class alone.
- The colours of a gradient do not change. When words fall on a pale part, move or enlarge the gradient.

## Text

Urbanist, in 400 for running text, 500 for names, buttons and headings of cards in the app, and 600 for the name of the product.

| Token | App | Website | For |
| --- | --- | --- | --- |
| `--text-small` | 12 | 15 | Explanations, states, keys |
| `--text-button` | 13 | 17 | Buttons |
| `--text-body` | 15 | 17 | Running text and rows |
| `--text-lead` | 19 | 19 to 22 | Names on gradients, the first lines of a page, the name of the product |
| `--text-heading` | 16 | 24 to 32 | A card |
| `--text-tab` | 26 | – | The four tabs |
| `--text-section` | – | 30 to 44 | A section beside something else |
| `--text-title` | 29 | 32 to 54 | A page of the app, a section of the website |
| `--text-display` | 43 | 42 to 84 | The first question of the app, the title of a page of the website |

The website is larger because it is read on phones and from further away. Numbers that matter are drawn in dots with `drawDots()`.

## Space, corners, shadows

- **Space:** `--s1` 4, `--s2` 8, `--s3` 12, `--s4` 16, `--s5` 20, `--s6` 24, `--s8` 32, `--s12` 48, `--s16` 64, `--s24` 96. The website has
  three more that grow with the window: `--gap`, `--space` and `--inside`.
- **Corners:** `--round-key` 8 for keys, `--round-inner` 18 for a box inside a card, `--round-tile` 25 for gradients, `--round-card` 33 for
  cards, `--round` for buttons, fields, rows and badges.
- **Shadows:** `--shadow-small` for what floats, `--shadow-large` for windows. Cards have none.
- Things drawn to scale, such as the computers, the slider and the rings, have sizes of their own.

## Parts

| Part | Rule |
| --- | --- |
| Button | `.dark` for the one main action, `.white` for the others, `.plain` for the least and for removing. 40 px high in the app, 48 on the website, 32 only in the zoom control. On the website a link that looks like one is `.button` too |
| Icon button | As wide as it is high, with an `aria-label` and a `title` |
| Badge | `.badge`, and `.badge.on` in lime for what is live |
| Key | `kbd`, one for each key. In a sentence: Ctrl+Alt+Esc |
| Card | `--card`, 33 px corners, 20 to 32 px inside. A box in it is `--raised` |
| Empty state | `.empty`, drawn by `renderEmpty()`: one sentence that says what the page is for, and the button that gets there. A known computer that is off is named |
| Error | One sentence that says what happened and what to do, next to its field. The field gets `aria-invalid` and the focus |
| Rybbon has stopped | The notice at the top of the page, and everything else rests |
| Confirmation | Only for what cannot be undone at once. The button says what happens, such as "Remove MacBook" |

**States.** Hover: a light line or one step brighter. Pressed: springs to 94 %. Focus: a 2 px line in `--ink`, 2 px away. Disabled: 55 %,
on every control, and nothing moves when pressed. Selected: `--raised`, or a ring in `--ink`. The icon of the open page is `--ink`
on `--raised`, the others `--faint`.

**The website on a phone** has the same parts as the large page, in the same order and made by the same code: the ring of files, the
pairs for sound, the scenes in orbit, the tray and the padlock. All of it is down the middle: a heading, one sentence, the picture. Only
three things differ. Pictures of the app stand in for the app to try, which is too small to use there. The files wait below the ring.
The grooves of the tray show the orb and the name alone, without the drawing and the words beside it.

**The arrow of the website.** Ink with a white edge on the light page, white with an ink edge on the dark one (`docs/img/cursor*`). A thin
ribbon follows it in one of seven colours, another one after every reload (`RIBBONS` in `docs/site.js`). It is gone a quarter of a second
after the mouse stops, and never there with reduced motion or on a touch screen.

**The name.** The icon and the website spell rybbon in letters of one thick round pen that touch, in ink on white. Under 48 px the icon
shows the r alone. In the Mac's menu bar it is a tile with the r cut out, in the colour of the bar. On the website the name is drawn stroke by stroke in 2 seconds when somebody arrives, not on every page after that,
and not with reduced motion. The app writes it only on its waiting screen: once after a start (1.4 seconds, a click or a key skips it) and over and
over while it installs an update. Its header and the quick panel keep the plain name. In low power mode it stands still.

**The side.** A strip of 112 px that is the same on every page: the name and the seven pages, each an icon with its name, all centred on one
line. Nothing in it ever moves. The name is level with the title of the page, the first icon with the cards under it, 93 px from the
top on every page. The computers are a column of Desk itself, with the switch that locks the cursor below them, as high as the strip of the response time. On the other pages a badge in the strip tells
when the cursor is locked or on another computer, or when somebody can see this screen. In a window under 760 px the pages stand
above the content, in the same place on every page too.

**The quick panel** has the computers as balls, eight round buttons and the scenes as small balls. What is lime is on. Everything keeps
its place, also what cannot be used right now, so that a button is always where it was the last time.

**The panel on the right** of Desk and Scenes starts and ends level with what stands beside it, under the title of the page. It has
one line for each thing it sets, with no box around it. On Desk it begins with the computer as a ball in its colour, with the name below. The
ball ripples when the cursor comes to that computer or when it is pressed, and is grey while the computer is offline. **Colour** and **Mouse and keys** open when pressed, one at a time.

**Contrast themes of Windows.** The colour tokens become the colours of the theme (`forced-colors` in `shared.css`). Every shape gets
a border, what is on or chosen gets the highlight colour, and gradients stay only on the small ones to choose from and on the drawn
computers. Check a new control there too.

**Sound** has no graph. The balls of colour show that it plays, and how loud.

**Camera** shows two balls, whose camera it is and where it is used. They melt into one another like drops, and light runs
across, only while a program uses the camera. There is no preview: the program on the other computer has its own.

**Scenes** are cards with a ball each, the name and what it does. Pointing at one puts its buttons in place of the words, and nothing moves. The panel of a scene has no boxes inside: the name is its title and can be typed over, with a switch next to it that turns the scene on, then one line each for colour, sound and microphone. The colours only show once that line is pressed.

## Motion

- What is pressed or switched springs: `--spring`.
- What appears comes in from the right, one after the other, out of a soft blur, with `reveal()`. It does not bounce.
- What changes place glides: `--glide`.
- Nothing moves with reduced motion, or in low power mode.

## Words

Sentence case, no full stop on buttons and labels. A button starts with a verb.

| Say | Not |
| --- | --- |
| Move cursor there, Bring cursor back, Send cursor back, Lock cursor here | Switch to it, Go there, Come back, Return to |
| Add computer, Remove computer | Pair, Forget |
| Share the sound, Share the microphone, Share the camera | Play the sound there |
| Connected, Offline, Here, In control | Online |
| Main computer: the one with the mouse and keyboard | Host, server, role |
| Desk, Files, Sound, Camera, Scenes, Copied, Settings | Any other name for these pages |
| General, Computers, Cursor, Low power | Any other name for the parts of Settings. Each has two cards or three, of five rows at most |

Keys are named as on the main computer: Option on a Mac, Alt on Windows. Dates: 24 December 2026 in a sentence, 24 Dec in a list.

## Sizes to check

App at 420 × 560, 900 × 700 and 1440 × 900. Website at 375, 768 and 1440 px. Light and dark, at 200 % text, and with the keyboard alone.
Everything that can be pressed is at least 24 px, and 44 px on the website outside of sentences.
