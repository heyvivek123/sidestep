# Design review with the Design plugin

24 December 2026, app 0.13.0 and website, commit `8463d8a`. Made with four skills of Anthropic's Design plugin: design critique,
design system audit, accessibility review (WCAG 2.1 AA) and UX copy. It builds on [UX_REVIEW.md](UX_REVIEW.md); what was fixed there
is not repeated. Nothing in the app or on the website was changed for this review.

Settled by the owner and not questioned here: the colours of the gradients, white words on them, no shadows, a plain website background.

**Checked:** every page of the app at 1440, 1280, 900 and 420 px, connected, alone, first start, pairing, quick panel, other screen; the
three pages of the website at 375, 768 and 1440 px; light and dark; keyboard; 200 % zoom; wider text spacing; a contrast theme of Windows.
**Not checked:** screen readers, and the installed apps on a real Mac and PC.

## Overall

The look is distinct and holds together: one accent, eight gradients that stand for computers, large quiet type. The biggest gaps are
not in the look but in **states**: which page is chosen, what is switched off, what cannot be used, and what is left when Windows takes the
colours away.

## Findings

| ID | Where | Finding | Severity | Recommendation |
| --- | --- | --- | --- | --- |
| R-01, fixed | App, all pages | With a contrast theme of Windows every switch disappears, and so do sliders' tracks, gradients, the chosen tab, the chosen computer and the outline of all buttons. Settings cannot be read or used (1.4.11, 4.1.2) | Critical | A `forced-colors` block in `shared.css` and `app.css`: borders on buttons, cards and switches, `Highlight` for what is chosen or on, and gradients kept with `forced-color-adjust: none` |
| R-02, fixed | App, top icons | Scenes, Copied or Settings chosen: white on almost white, 1.08 : 1 against the others (1.23 in dark). One cannot see where one is | Moderate | The rule of the tabs: grey icon, and `--ink` when chosen |
| R-03, fixed | App, Scenes, Sound | Lists, fields, switches and sliders that are disabled look exactly like working ones. Only buttons have a disabled look | Moderate | One rule for all controls, 55 % as on buttons |
| R-04 | App, controls | A switch that is off is 1.24 : 1 against its card and its outline 1.33; fields 1.33. 3 : 1 is needed (1.4.11). The knob helps, the shape does not | Moderate | A token `--edge` at 3 : 1 for the outline of switches and fields only |
| R-05 | App, Scenes and Copied | Two of the seven pages are only small icons without words. Scenes is one of the best features and the hardest to find | Moderate | Show the name beside the icon of the chosen page, or make Scenes a fifth tab |
| R-06, fixed | App, Sound | While off, each card shows a large white box with an empty graph, taller than all of its controls | Moderate | Show the graph when it is live |
| R-07, fixed | App, Sound | The two cards are out of line by one line of text at 1440 px, because one explanation is longer | Minor | Shorter text, see the words below |
| R-08, fixed | App, Settings in a narrow window | "Quit Sidestep" stands in the middle of the page, between two groups | Moderate | Last on the page |
| R-09 | App, Camera | Off is said three times: badge, picture and switch | Minor | Drop the badge while off |
| R-10 | App, page heads | First card 16 px below the head on Desk and Scenes, 20 on the others | Minor | 20 everywhere |
| R-11 | App, pairing | The code expires after 5 minutes without a sign that it is about to (2.2.1) | Minor | Show the time left in the last minute, or a new code by itself |
| R-12 | App, gradients | White reaches 1.6 : 1 on coral, 2.1 on amber, 2.2 on meadow, 2.3 on green | Known, D-04 | Measured idea: move the same gradient so that its deep end is behind the words: coral 1.8 to 2.5, green 2.5 to 2.9, meadow 2.3 to 2.6. Amber cannot gain. Costs some of the pale end |
| R-13 | Website, live app | Shown at 72 %, so its small text is about 9 px | Minor | Scale it to at least 80 % from 1440 px up |
| R-14 | Website, Guide | Has "Know the limits", but no "If something does not work". The help for the Mac's permission is only on the download page | Moderate | One section: not found, cursor does not move, no sound |
| R-15 | App | Buttons are 40 px high, 44 is advised for fingers. Fine for a mouse; touch screens on PCs are the exception | Minor | Leave, as in the Figma file |

## Design system

**23 kinds of parts looked at, 9 issues. Score 78 of 100**, a judgement: tokens 9 of 10, consistency 8, parts and their states 7, names 6, documentation 7.

### Tokens

| Kind | Defined | Written by hand |
| --- | --- | --- |
| Colours | 21, light and dark | 1 (black behind a full screen) |
| Gradients | 8 | 1 (the gauge on the website) |
| Text sizes | 9 names, app and website | 0 |
| Line height, letter spacing | **none** | 12 and 9 different values |
| Space | 10 steps, 3 fluid on the website | 2 in the app, 29 on the website, mostly inside `clamp()` |
| Corners | 5 | 2, for the drawn computers |
| Shadows | 2 | 0 |
| Motion | spring, glide | the curve of `--glide` typed 5 more times; 10 durations by hand |
| Layers (`z-index`) | **none** | 5 values |
| Width of fields | **none** | 190, 194, 200, 250 and 260 px for the same list |
| Break points | **none** | 9 widths |

### Names

| Issue | Where | Standard |
| --- | --- | --- |
| `.dark` is light in dark mode, `.white` is dark | Buttons | `.primary`, `.secondary`, `.quiet` |
| The same class means different things in the app and on the website | `.card .tile .quick .rings .beacon .face .name` | Shared parts in `shared.css`, the rest with a name of its own |
| `.gear` is every icon button | Top icons | `.icon-button` |

### Parts

| Part | Variants | States missing | Documented |
| --- | --- | --- | --- |
| Button | 3 | loading (only the word changes) | Yes |
| Icon button | 2 | clear chosen state (R-02) | Partly |
| Switch, slider, field, list, time | 1 each | hover, disabled | **No** |
| Tabs | 2 | – | **No** |
| Computer row, gradient tile, gradient picker | 1 to 3 | – | **No** |
| Badge, key, card, empty state, error, confirmation | 1 to 2 | – | Yes |
| Message, progress, graphs | 1 to 5 | – | **No** |

## Words

| Now | Better | Why |
| --- | --- | --- |
| "Everything the first computer plays, through whatever the second one uses: earphones or speakers." | "What Windows PC plays, heard on MacBook." | Names instead of first and second; one line (R-07) |
| "Speak into the first computer and use it in calls and recordings on the second." | "Speak into MacBook, in calls on Windows PC." | Same |
| Listen, Hear Windows PC, Share the sound | "Listen" as the name everywhere, "Share the sound" on the switch | Three names for one thing |
| "Control this one" (confirmation) | "Change and disconnect" | Says what happens |
| Programs, apps | "Apps" | Two words for one thing |
| "Type the code" (website), "Enter the code" (app) | "Enter the code" | Same |
| "As it stands on your desk" (website), "as it sits" (app) | "As it stands" | Same |
| "Updates by themselves" | "Updates itself" | Reads as English |
| "Time at the edge before switching" | "Wait at the edge" | Shorter |

## What works well

- The gradient is the identity of a computer on every page, in the quick panel and on the website.
- Keyboard: every control on every page has a visible ring; dialogs hold the focus and give it back; the screens on the desk move with the arrow keys.
- Nothing runs out of the window at 200 % zoom, and wider text spacing cuts off nothing that matters.
- Empty pages say what to do. Removing asks first, names the thing and says what follows.
- Grey text is 4.6 : 1 or better on every surface, in light and dark.

## Order to do it in

1. **R-01, R-03, R-04:** one pass over the states of controls. Little work, and the only thing that blocks somebody.
2. **R-02, R-05:** show where one is, and make Scenes easier to find.
3. **R-06 to R-10 and the words:** calmer Sound page, one line of text each.
4. **Design system:** names of buttons, tokens for motion, line height and field width, and the undocumented parts.
