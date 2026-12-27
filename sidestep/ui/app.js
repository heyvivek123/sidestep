"use strict";

/** The keys of the shortcuts, on the keyboard that they are pressed on. */
const KEYS = () => (desk?.os === "macos" ? ["Ctrl", "Option"] : ["Ctrl", "Alt"]);
const OS = { windows: "Windows", macos: "macOS", linux: "Linux" };
let shown = "";
let page = "desk";
let selected; // a computer's id, or null once the person has closed it
let dragging = false;

function openDialog(dialog) {
  if (dialog.open) return;
  dialog.showModal();
  reveal([dialog], 0);
  reveal(dialog.children, 24, 60);
}

function closeDialog(dialog) {
  if (!dialog.open || dialog.classList.contains("closing")) return;
  if (still.matches) { dialog.close(); return; }
  dialog.classList.add("closing"); // the page behind is usable again once this ends
  setTimeout(() => { dialog.classList.remove("closing"); dialog.close(); }, 160);
}

/** Rebuild node's contents only when what they show has changed, so that animations are not cut short. */
function keep(node, shows, build) {
  const drawn = JSON.stringify(shows);
  if (node.dataset.drawn === drawn) return;
  const had = new Set([...node.children].map((child) => child.dataset.id));
  node.dataset.drawn = drawn;
  node.replaceChildren(...build());
  reveal([...node.children].filter((child) => !had.has(child.dataset.id)));
}

function confirmAction(title, text, action, then) {
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-yes").textContent = action;
  $("confirm-yes").onclick = () => { closeDialog($("confirm")); then(); };
  openDialog($("confirm"));
}

async function refresh() {
  if (document.hidden) return; // nobody is looking
  try {
    await fetchState();
  } catch (e) {
    stopped(e.message);
    return;
  }
  if (gone) { gone = false; shown = ""; rest(false); }
  // Response times change every second. They have a graph of their own, so the rest can stay.
  const next = JSON.stringify(state, (key, value) => (key === "delays" ? value.length > 0 : value));
  if (dragging) return;
  if (next === shown) {
    if (page === "desk" && desk) renderPace(find(selected));
    return;
  }
  shown = next;
  render();
}

let gone = false;

const rest = (on) => { for (const part of document.querySelectorAll("#choose, .side, .app > .dock, .page > section")) part.inert = on; };

/** Rybbon itself has stopped: say so where it cannot be missed. Nothing in the window works until it is back. */
function stopped(why) {
  if (gone) return;
  if (updating) { // it is restarting, which takes a moment
    late ||= setTimeout(() => { updating = false; leave(); stopped(why); }, 60000);
    return;
  }
  gone = true;
  rest(true);
  if (!state?.role) return toast(why);
  $("fix-problem").hidden = true;
  $("problem-text").textContent = why;
  if ($("problem").hidden) { $("problem").hidden = false; reveal([$("problem")]); }
  document.querySelector(".page").scrollTop = 0;
  $("dock").hidden = true;
}

/* Waiting: the name writes itself, in the letters of the icon (packaging/make_icon.py) */

// Each stroke: when it starts and how long it takes, in seconds, and its line.
const NAME = [
  [0, 0.24, "M0 0V-105A105 105 0 0 1 140.9-203.7"],
  [0.2, 0.24, "M237-210V-92.4a92.4 92.4 0 0 0 184.8 0"],
  [0.42, 0.26, "M421.8-210V42A92.4 108 0 0 1 272.5 127.1"],
  [0.64, 0.42, "M511.8-385V-105a105 105 0 0 0 210 0a105 105 0 0 0-210 0"],
  [0.98, 0.42, "M811.8-385V-105a105 105 0 0 0 210 0a105 105 0 0 0-210 0"],
  [1.32, 0.34, "M1321.8-105a105 105 0 1 0-210 0a105 105 0 1 0 210 0"],
  [1.6, 0.36, "M1411.8 0V-117.6a92.4 92.4 0 0 1 184.8 0V0"],
];
const ROUND = 3400; // written, read, and wiped away again from the front

function writeName(again) {
  let logo = $("wait").querySelector("svg");
  if (!logo) {
    $("wait").insertAdjacentHTML("afterbegin", `<svg viewBox="-56 -441 1709 647" role="img" aria-label="Rybbon">${NAME.map(([,, line]) => `<path pathLength="1" d="${line}"/>`).join("")}</svg>`);
    logo = $("wait").firstElementChild;
  }
  if (still.matches) return [];
  return [...logo.children].map((path, i) => {
    const [at, long] = NAME[i].map((n) => n * 1000), pen = "cubic-bezier(.45, .1, .4, 1)";
    // Unseen until its turn: the round end of the pen would show as a dot.
    const written = [{ strokeDashoffset: 1, opacity: 0 }, { strokeDashoffset: .99, opacity: 1, offset: .01 }, { strokeDashoffset: 0, opacity: 1 }];
    if (!again) return path.animate(written, { delay: at, duration: long, easing: pen, fill: "backwards" });
    const wipe = 2700 + at * .25;
    return path.animate([
      { strokeDashoffset: 1, opacity: 0 }, { strokeDashoffset: 1, opacity: 0, offset: at / ROUND },
      { strokeDashoffset: .99, opacity: 1, offset: at / ROUND + .001, easing: pen },
      { strokeDashoffset: 0, opacity: 1, offset: (at + long) / ROUND }, { strokeDashoffset: 0, opacity: 1, offset: wipe / ROUND, easing: "ease-in" },
      { strokeDashoffset: -.99, opacity: 1, offset: (wipe + 200) / ROUND }, { strokeDashoffset: -1, opacity: 0, offset: (wipe + 201) / ROUND },
      { strokeDashoffset: -1, opacity: 0 }], { duration: ROUND, iterations: Infinity });
  });
}

/** The first look at the window after a start. A click or a key goes straight on. */
async function welcome() {
  if (still.matches || self !== top || sessionStorage.welcomed) return; // nor inside the website
  sessionStorage.welcomed = true;
  $("wait").hidden = false;
  const strokes = writeName();
  const skip = () => strokes.forEach((s) => s.finish());
  addEventListener("pointerdown", skip);
  addEventListener("keydown", skip);
  for (const stroke of strokes) stroke.playbackRate = 1.6;
  await Promise.all(strokes.map((s) => s.finished));
  await new Promise((done) => setTimeout(done, 200));
  removeEventListener("pointerdown", skip);
  removeEventListener("keydown", skip);
  leave();
}

function leave() {
  $("wait").classList.add("done");
  setTimeout(() => { if ($("wait").classList.contains("done")) $("wait").hidden = true; }, still.matches ? 0 : 250);
}

let updating = false; // whether an update is being installed, which ends with a restart
let late; // when to stop believing in that

function renderWait() {
  const now = state.update.status === "installing";
  if (now === updating) return;
  updating = now;
  clearTimeout(late);
  late = 0;
  rest(now);
  if (!now) {
    $("wait").querySelectorAll("path").forEach((path) => path.getAnimations().forEach((a) => a.cancel()));
    return leave();
  }
  $("wait-title").textContent = `Installing version ${state.update.latest}`;
  $("wait-more").textContent = "Rybbon restarts by itself in a moment.";
  $("wait").classList.remove("done");
  $("wait").hidden = false;
  writeName(true);
}

/* Drawing */

let entered; // the page last shown, to animate only when it changes
let opening; // done once the name has been written

function render() {
  // Parts are rebuilt on change, so put keyboard focus back where it was.
  const focus = document.activeElement?.id;
  applyTheme();
  if (!opening) opening = welcome().then(() => { opening = "done"; render(); });
  if (opening !== "done") return;

  $("choose").hidden = Boolean(state.role);
  $("app").hidden = !state.role;
  if (state.role) {
    const problem = state.error || state.problem;
    if (problem && $("problem").hidden) requestAnimationFrame(() => reveal([$("problem")]));
    $("problem").hidden = !problem;
    $("problem-text").textContent = problem || "";
    $("fix-problem").hidden = Boolean(state.error) || !state.fixable;
    for (const button of document.querySelectorAll("[data-page]")) {
      if (button.dataset.page === page) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    if (state.role === "host") adding = false;
    $("page-desk").hidden = page !== "desk" || !desk || adding;
    $("page-link").hidden = page !== "desk" || (desk && !adding);
    $("page-files").hidden = page !== "files";
    $("page-sound").hidden = page !== "sound";
    $("page-camera").hidden = page !== "camera";
    $("page-scenes").hidden = page !== "scenes";
    $("page-copied").hidden = page !== "copied";
    $("page-settings").hidden = page !== "settings";
    arrange();
    renderSide();
    if (desk) renderDesk();
    if (state.role === "guest") renderGuest();
    renderFiles();
    renderSound();
    renderCamera();
    renderScenes();
    renderCopied();
    renderSettings();
    renderWait();
  }
  const now = state.role ? `${state.role} ${page} ${!desk || adding}` : "choose";
  if (now !== entered) {
    if (!entered || entered === "choose") reveal(document.querySelectorAll(".choose:not([hidden]) > *, .top > *"));
    const section = document.querySelector(".page > section:not([hidden])");
    if (state.role) reveal(section.children);
    $("app").classList.toggle("away", page !== "desk");
    entered = now;
  }
  if (focus && document.activeElement?.id !== focus) $(focus)?.focus();
}

function show(name) {
  const same = page === name;
  page = name;
  render();
  if (same) return;
  document.querySelector(".page").scrollTop = 0;
  scrollTo(0, 0);
}

/** The computers and the state of the cursor stand on the page for them. In a narrow window that state comes last, on every page. */
const narrow = matchMedia("(max-width: 760px)");
function arrange() {
  const list = $("list"), section = $(!desk || adding ? "page-link" : "page-desk");
  const put = (node, where) => node.parentNode !== where && where.append(node);
  if (list.parentNode !== section) section.firstElementChild.after(list);
  put($("dock"), narrow.matches ? $("app") : list);
}

/** Whether files can go straight there from here. */
const reaches = (id) => peers().some((p) => p.id === id && p.online);

const rows = new Map(); // kept between draws so that selecting animates

/** A line in the sidebar. Selecting one makes it narrower and pops out a button that closes it. */
function row({ id, name, os, lit, here }) {
  let node = rows.get(id);
  if (!node) {
    node = el("div", { className: "line" },
      el("button", { className: "pill" }, icon("screen"), el("span", { className: "name" }), badge("")),
      el("div", { className: "slot" }, el("button", { className: "round" }, icon("close"))));
    rows.set(id, node);
    if (entered) reveal([node]);
  }
  const pill = node.firstChild;
  pill.querySelector("use").setAttribute("href", os === "macos" ? "#i-laptop" : "#i-screen");
  pill.querySelector(".name").textContent = pill.title = name;
  const tag = pill.querySelector(".badge");
  const active = !here && desk?.active === id;
  say(tag, here ? "Here" : active ? "In control" : lit ? "Connected" : "Offline");
  tag.classList.toggle("on", active);
  const picked = page === "desk" && id === selected && !adding;
  node.classList.toggle("picked", picked);
  pill.id = "pill-" + id;
  pill.setAttribute("aria-pressed", picked);
  pill.onclick = () => { selected = id; adding = false; show("desk"); };
  acceptFiles(pill, reaches(id) ? id : null);
  const close = node.querySelector(".round");
  close.title = close.ariaLabel = `Close ${name}`;
  close.onclick = () => { selected = null; pill.focus({ focusVisible: false }); render(); };
  return node;
}

function renderSide() {
  const all = computers();
  if (selected !== null && !find(selected)) selected = all.find((c) => !c.here)?.id;
  const wanted = all.map(row);
  if (desk) wanted.push($("add") || el("button", { id: "add", className: "pill", onclick: () => run("start_pairing") },
    icon("plus"), el("span", { className: "name", textContent: "Add computer" })));
  for (const [id, node] of rows) if (!wanted.includes(node)) rows.delete(id);
  for (const node of [...$("computers").children]) if (!wanted.includes(node)) node.remove();
  wanted.forEach((node, i) => {
    if ($("computers").children[i] !== node) $("computers").insertBefore(node, $("computers").children[i] || null);
  });

  const online = all.filter((c) => !c.here && c.online).length;
  const watchers = state.watched_by.length ? `Screen seen on ${state.watched_by.join(" and ")}` : "";
  const ready = desk?.online, where = ready && all.find(hasCursor), at = !where ? "" : where.here ? "Here" : "On " + where.name;
  // One line to keep the cursor where it is. It also says so when somebody can see this screen.
  const locks = ready && (online > 0 || desk.locked);
  $("dock").hidden = !locks && !watchers;
  $("lock").hidden = !locks;
  $("lock").checked = Boolean(desk?.locked);
  say($("summary"), locks ? "Lock cursor" : "This computer");
  say($("summary-more"), watchers || at);

  // What the strip still tells on the other pages.
  const note = $("note"), told = desk?.active ? "Live" : watchers ? "Seen" : ready && desk.locked ? "Locked" : "";
  $("app").classList.toggle("telling", Boolean(told));
  note.hidden = !told || page === "desk"; // where the line itself is
  say(note, told);
  note.title = note.ariaLabel = [at && "Cursor " + at[0].toLowerCase() + at.slice(1), ready && desk.locked && "locked", watchers].filter(Boolean).join(", ");
  note.classList.toggle("on", Boolean(desk?.active));
  note.onclick = () => show("desk");
}

$("lock").onchange = (e) => run("set_locked", { locked: e.target.checked });

/* The desk */

const GAP = 12, SHAPE = .92; // around each computer, and how wide its place is for its height

const FULL = 240; // the width of a computer's place at 100%
let view = null; // the part of the desk being looked at, { w, x, y }, or null for all of it

/** The view that shows every computer. */
function wholeDesk() {
  const xs = [0, ...desk.devices.map((d) => d.x)], ys = [0, ...desk.devices.map((d) => d.y)];
  const [left, right, top, bottom] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const { clientWidth, clientHeight } = $("desk"), free = clientHeight < 400 ? 48 : 0; // for the zoom control
  const w = Math.min(280, clientWidth / (right - left + 1.35), ((clientHeight - free) / (bottom - top + 1.3)) * SHAPE);
  return { w, x: (left + right) / 2, y: (top + bottom) / 2 + (free / 2 / w) * SHAPE, left, right, top, bottom };
}

/** Tile size and origin for the view, and the places around the computers where one can be dropped. */
function layout() {
  const { left, right, top, bottom, ...whole } = wholeDesk(), { w, x: midX, y: midY } = view || whole, h = w / SHAPE;
  const { clientWidth, clientHeight } = $("desk");
  return {
    w: w - GAP, h: h - GAP, small: w < 135,
    at: (x, y) => [clientWidth / 2 + (x - midX) * w - (w - GAP) / 2, clientHeight / 2 + (y - midY) * h - (h - GAP) / 2],
    left: Math.max(-3, left - 1), right: Math.min(3, right + 1),
    top: Math.max(-3, top - 1), bottom: Math.min(3, bottom + 1),
  };
}

function place(node, x, y, box) {
  const [left, top] = box.at(x, y);
  Object.assign(node.style, { left: left + "px", top: top + "px", width: box.w + "px", height: box.h + "px" });
}

function where(d) {
  const parts = [];
  if (d.y) parts.push(d.y < 0 ? "above" : "below");
  if (d.x) parts.push(d.x < 0 ? "left" : "right");
  return parts.join(" and ");
}

const tiles = new Map(); // kept between draws so that moves animate
const isLaptop = (d) => (d.os === "macos" ? !/mini|imac|studio|mac pro/i.test(d.name) : /laptop|book/i.test(d.name));

function renderDesk() {
  $("desk-hint").textContent = !desk.online ? `${desk.name} is off or not connected. Open Rybbon on it, and the two connect by themselves.`
    : desk.devices.length
    ? `Place each screen as it sits on your desk. ${/Mac/.test(navigator.platform) ? "Pinch" : "Ctrl and scroll"} to zoom, drag the background to move.`
    : "Add your first computer and its screen will appear next to this one.";
  renderPanel(find(selected));
  renderPace(find(selected));
  if (!$("page-desk").hidden) drawDesk();

  if (desk.code) {
    const fresh = !$("pairing").open;
    drawDots($("pairing-code"), desk.code.slice(0, 3) + " " + desk.code.slice(3), "Code " + [...desk.code].join(" "));
    say($("pairing-where"), desk.name);
    $("pairing-address").textContent = desk.address
      ? "Address " + desk.address : "Connect this computer to your network first";
    openDialog($("pairing"));
    if (fresh) reveal($("pairing-code").children, 24, 160);
  } else {
    closeDialog($("pairing"));
  }
}

function drawDesk() {
  const wanted = computers();
  if (view && wanted.length !== tiles.size) view = null; // show the computer that came
  const table = $("desk"), box = layout();
  for (const spot of table.querySelectorAll(".spot")) spot.remove();
  for (let y = box.top; y <= box.bottom; y++) {
    for (let x = box.left; x <= box.right; x++) {
      if (!x && !y) continue;
      const spot = el("div", { className: "spot" });
      spot.dataset.x = x;
      spot.dataset.y = y;
      place(spot, x, y, box);
      table.prepend(spot);
    }
  }
  for (const [id, tile] of tiles) {
    if (!wanted.some((d) => d.id === id)) { tile.remove(); tiles.delete(id); }
  }
  for (const d of wanted) {
    let tile = tiles.get(d.id);
    if (!tile) {
      tile = el("button", { id: "tile-" + d.id });
      tiles.set(d.id, tile);
      table.append(tile);
      tile.device = new Device(tile, el("span"));
      tile.append(el("span", { className: "label" }));
      turnWithPointer(tile);
      reveal([tile], 24, tiles.size * 60);
    }
    const active = hasCursor(d), { lit } = d;
    const status = d.here ? "This computer" : active && !d.main ? "In control" : lit ? "Connected" : "Offline";
    tile.className = ["screen", d.main && "fixed", !lit && "offline", d.id === selected && "selected"].filter(Boolean).join(" ");
    putOn(tile.device.face, "face aura", lit ? d.look : "offline");
    const shows = [d.name, status, active && lit].join();
    if (tile.dataset.shows !== shows) {
      const beacon = active && lit ? el("span", { className: "beacon" }) : null;
      if (beacon) reveal([beacon], 0);
      tile.dataset.shows = shows;
      tile.device.face.replaceChildren(...(beacon ? [beacon] : []));
      tile.querySelector(".label").replaceChildren(el("b", { textContent: d.name }), el("span", { textContent: status }));
    }
    // Those at the sides are turned a little towards the middle.
    tile.device.set({ laptop: isLaptop(d), yaw: d.x ? -.32 * Math.sign(d.x) : .12, faint: !lit });
    wireTile(tile, d, status);
  }
  placeDesk();
}

/** Put everything on the desk where the view has it. */
function placeDesk() {
  const box = layout();
  $("desk").classList.toggle("small", box.small);
  for (const spot of $("desk").querySelectorAll(".spot")) place(spot, spot.dataset.x, spot.dataset.y, box);
  for (const [id, tile] of tiles) {
    const { x, y } = desk.devices.find((d) => d.id === id) || { x: 0, y: 0 };
    place(tile, x, y, box);
  }
  $("zoom-now").textContent = Math.round((box.w + GAP) / FULL * 100) + "%";
  $("zoom-fit").hidden = !view;
}

let settling, placing;

/** Look at another part of the desk. A hand that moves it is followed at once; a button glides there. */
function look(next, byHand = true) {
  const { left, right, top, bottom } = wholeDesk(), within = (v, least, most) => Math.min(most, Math.max(least, v));
  view = next && { w: within(next.w, FULL / 4, FULL * 4), x: within(next.x, left - 1, right + 1), y: within(next.y, top - 1, bottom + 1) };
  if (byHand) {
    $("desk").classList.add("held");
    clearTimeout(settling);
    settling = setTimeout(() => $("desk").classList.remove("held"), 160);
  }
  placing ||= requestAnimationFrame(() => { placing = 0; placeDesk(); });
}

/** Zoom to a width for each place, keeping what is at a point of the window where it is. */
function zoomTo(w, at, byHand) {
  const from = view || wholeDesk(), r = $("desk").getBoundingClientRect();
  const [px, py] = at ? [at.clientX - r.x - r.width / 2, at.clientY - r.y - r.height / 2] : [0, 0];
  w = Math.min(FULL * 4, Math.max(FULL / 4, w));
  look({ w, x: from.x + px / from.w - px / w, y: from.y + (py / from.w - py / w) * SHAPE }, byHand);
}

function pan(dx, dy) {
  const from = view || wholeDesk();
  look({ w: from.w, x: from.x - dx / from.w, y: from.y - (dy / from.w) * SHAPE });
}

function wireDesk() {
  const table = $("desk"), width = () => (view || wholeDesk()).w;
  const page = table.closest(".page");
  table.addEventListener("wheel", (e) => {
    const lines = e.deltaMode ? 30 : 1, [dx, dy] = [e.deltaX * lines, e.deltaY * lines];
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      if (!pinched) zoomTo(width() * Math.exp(-Math.max(-25, Math.min(25, dy)) * .01), e, true);
    } else if (page.scrollHeight <= page.clientHeight + 1 && document.documentElement.scrollHeight <= innerHeight + 1) {
      e.preventDefault(); // where the page itself scrolls, let it
      pan(-dx, -dy);
    }
  }, { passive: false });
  // A pinch on a Mac's trackpad.
  let pinched = 0;
  table.addEventListener("gesturestart", (e) => { e.preventDefault(); pinched = width(); });
  table.addEventListener("gesturechange", (e) => { e.preventDefault(); zoomTo(pinched * e.scale, e, true); });
  table.addEventListener("gestureend", (e) => { e.preventDefault(); pinched = 0; });

  // The background with the left button, or anything with the middle one.
  table.addEventListener("pointerdown", (e) => {
    const background = e.target === table || e.target.classList.contains("spot");
    if (e.pointerType === "touch" || !(e.button === 1 || (e.button === 0 && background))) return;
    e.preventDefault();
    table.setPointerCapture(e.pointerId);
    table.classList.add("panning");
    let last = e;
    table.onpointermove = (now) => { pan(now.clientX - last.clientX, now.clientY - last.clientY); last = now; };
    table.onlostpointercapture = () => { table.onpointermove = null; table.classList.remove("panning"); };
  });

  const near = (by) => zoomTo(width() * by, null, false);
  $("zoom-in").onclick = () => near(1.25);
  $("zoom-out").onclick = () => near(.8);
  $("zoom-fit").onclick = () => look(null, false);
  addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || table.closest("section").hidden || !state?.role) return;
    const act = { "=": () => near(1.25), "+": () => near(1.25), "-": () => near(.8), 0: () => look(null, false) }[e.key];
    if (act) { e.preventDefault(); act(); }
  });
}
wireDesk();

/** Turn a computer after the pointer while it is over it. */
function turnWithPointer(tile) {
  const { device } = tile;
  tile.addEventListener("pointermove", (e) => {
    if (dragging || still.matches || e.pointerType === "touch") return;
    const r = tile.getBoundingClientRect(), way = (at, from, size) => Math.min(1, Math.max(-1, ((at - from) / size) * 2 - 1));
    device.goal = { yaw: way(e.clientX, r.x, r.width) * .75, pitch: device.rest.pitch + way(e.clientY, r.y, r.height) * .22 };
    device.move();
  });
  tile.addEventListener("pointerleave", () => { device.goal = null; device.move(); });
}

function wireTile(tile, d, status) {
  tile.title = d.main ? d.name : `${d.name}. Drag it, or press the arrow keys, to move it.`;
  tile.setAttribute("aria-label", [d.name, status, where(d)].filter(Boolean).join(", "));
  tile.setAttribute("aria-pressed", d.id === selected);
  tile.onclick = () => { selected = d.id; render(); };
  acceptFiles(tile, reaches(d.id) ? d.id : null);
  tile.onkeydown = tile.onpointerdown = null;
  if (d.main) return; // the others are placed around it
  tile.onkeydown = (e) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!step) return;
    e.preventDefault();
    let [x, y] = [d.x + step[0], d.y + step[1]];
    if (!x && !y) [x, y] = step; // hop over this computer
    if (Math.max(Math.abs(x), Math.abs(y)) <= 3) run("move_device", { id: d.id, x, y });
  };
  tile.onpointerdown = (e) => startDrag(e, d, tile);
}

function startDrag(start, d, tile) {
  if (start.button) return;
  tile.setPointerCapture(start.pointerId);
  let target = null, last = [start.clientX, start.clientY];
  tile.onpointermove = (e) => {
    const [dx, dy] = [e.clientX - start.clientX, e.clientY - start.clientY];
    if (!dragging && Math.hypot(dx, dy) < 5) return;
    dragging = true;
    selected = d.id;
    $("desk").classList.add("dragging");
    tile.classList.add("lifted");
    tile.style.translate = `${dx}px ${dy}px`;
    // It swings with the hand that moves it.
    const { device } = tile, swing = (now, by) => Math.min(.7, Math.max(-.7, now + by * .012));
    device.goal = null;
    if (!still.matches) {
      device.push = { yaw: swing(device.push.yaw, e.clientX - last[0]), pitch: swing(device.push.pitch, e.clientY - last[1]) * .7 };
      device.move();
    }
    last = [e.clientX, e.clientY];
    // The nearest place to the middle of the screen being dragged.
    const r = tile.getBoundingClientRect();
    const distance = (spot) => {
      const s = spot.getBoundingClientRect();
      return Math.hypot(s.x - r.x, s.y - r.y);
    };
    const near = [...$("desk").querySelectorAll(".spot")].reduce((a, b) => (distance(a) <= distance(b) ? a : b));
    target?.classList.remove("target");
    target = distance(near) < r.width * 0.7 ? near : null;
    target?.classList.add("target");
  };
  tile.onpointerup = tile.onpointercancel = async (e) => {
    tile.onpointermove = tile.onpointerup = tile.onpointercancel = null;
    if (!dragging) return;
    dragging = false;
    shown = "";
    $("desk").classList.remove("dragging");
    const spot = e.type === "pointerup" && target?.dataset;
    const from = tile.getBoundingClientRect();
    if (spot) {
      await run("move_device", { id: d.id, x: Number(spot.x), y: Number(spot.y) });
    } else {
      render();
    }
    // Glide from where it was let go to its new place.
    tile.style.translate = "";
    tile.style.transition = "none";
    const to = tile.getBoundingClientRect();
    tile.offsetWidth; // apply the new place before transitions come back
    tile.style.transition = "";
    const middle = (r) => [r.x + r.width / 2, r.y + r.height / 2];
    const [a, b] = [middle(from), middle(to)];
    if (!still.matches) tile.animate(
      [{ translate: `${a[0] - b[0]}px ${a[1] - b[1]}px`, scale: "1.06" }, { translate: "0px 0px", scale: "1" }],
      { duration: 500, easing: GLIDE });
  };
}

function fill(range) {
  range.style.setProperty("--fill", ((range.value - range.min) / (range.max - range.min)) * 100 + "%");
}

let panel; // the parts of the panel that change, for the computer it was built for

const LOOKS = ["green", "ember", "pink", "amber", "sunset", "teal", "coral", "meadow", "lagoon", "dusk", "graphite", "violet", "garnet", "aurora", "citrus", "pine"];

/** The gradients to choose from, with those that people made after them. key tells them from those of other computers and scenes. */
function lookPicker(key, pick) {
  const grid = el("div", { role: "group", ariaLabel: "Colour" });
  const add = el("button", { type: "button", id: "new-orb-" + key, className: "white" }, icon("plus"), "Make your own");
  const edit = el("button", { type: "button", id: "edit-orb-" + key, className: "white", textContent: "Edit orb" });
  return Object.assign(el("div", { className: "looks" }, grid, el("div", { className: "own-orbs" }, add, edit)), { grid, add, edit, pick, key });
}

/** Show which one is chosen, and who else uses the others: no two computers have the same. */
function showLooks(node, chosen, users = computers()) {
  const { grid, add, edit, pick, key } = node, orbs = desk?.orbs || [], orb = orbs.find((o) => o.look === chosen);
  const all = [...LOOKS.map((look) => ({ id: look, look, name: look[0].toUpperCase() + look.slice(1) })), ...orbs];
  if (isOwn(chosen) && !orb) all.push({ id: "other", look: chosen, name: "Your orb" }); // the main computer has not told of it
  keep(grid, all.map(({ id, look }) => [id, look]), () => all.map(({ id, look }) => {
    const button = el("button", { type: "button", id: `look-${id}-${key}`, onclick: () => pick(look) });
    button.dataset.id = id;
    putOn(button, "swatch", look);
    return button;
  }));
  all.forEach(({ look, name }, i) => {
    const button = grid.children[i], owner = users.find((c) => c.look === look);
    button.setAttribute("aria-pressed", look === chosen);
    button.title = name + (owner && look !== chosen ? `: trades with ${owner.name}` : "");
    button.ariaLabel = button.title;
  });
  add.parentNode.hidden = !desk?.orbs; // the main computer has a version without them
  edit.hidden = !orb;
  add.onclick = () => openMaker(chosen, null, pick);
  edit.onclick = () => openMaker(chosen, orb, pick);
}

/** One line of a panel that opens what is under it, and closes the one that was open. */
function foldLine(id, name, under, now) {
  under.hidden = true;
  const line = el("button", { type: "button", id, className: "plain fold", ariaExpanded: "false", onclick: () => {
    for (const other of line.parentNode.querySelectorAll(".fold")) {
      const open = other === line && under.hidden;
      other.ariaExpanded = String(open);
      other.nextElementSibling.hidden = !open;
    }
    reveal([under], 10);
  } }, name, el("span", {}, now, icon("down")));
  return [line, under];
}

/** The line with the chosen gradient. The others are under it. */
function colourLine(key, pick, users) {
  const looks = lookPicker(key, pick), dot = el("i");
  return { nodes: foldLine("colour-" + key, "Colour", looks, dot), show: (look) => { putOn(dot, "swatch", look); showLooks(looks, look, users); } };
}

function renderPanel(d) {
  const hidden = $("panel").hidden, width = $("desk").offsetWidth;
  $("panel").hidden = !d;
  $("page-desk").classList.toggle("alone", !d);
  if (!d) {
    // The desk grows into the space the panel leaves.
    if (!hidden && entered && !still.matches) $("desk").animate(
      [{ clipPath: `inset(0 ${$("desk").offsetWidth - width}px 0 0 round 33px)` }, { clipPath: "inset(0 0 0 0 round 33px)" }],
      { duration: 420, easing: "cubic-bezier(.2, .8, .2, 1)" });
    panel = null;
    return;
  }
  if (panel?.id !== d.id || panel.main !== d.main || panel.here !== d.here || panel.os !== d.os) {
    buildPanel(d);
    if (entered) reveal($("panel").children);
  }
  const active = !d.main && hasCursor(d);
  panel.orb.wear(d.here || d.online ? d.look : "offline", null);
  if (active && panel.active === false) panel.orb.press(); // the cursor has just come
  panel.active = active;
  say(panel.name, d.name);
  const now = active ? "In control" : d.here ? "This computer" : "Connected";
  say(panel.about, !d.here && !d.online ? "Offline. Open Rybbon there to reconnect." : OS[d.os] ? `${OS[d.os]}, ${now.toLowerCase()}` : now);
  // The cursor can go to a computer that is connected, or back to the main one.
  panel.jump.hidden = !desk.online || (d.main ? !desk.active : !d.online);
  say(panel.jumpText, active ? (d.here ? "Send cursor back" : "Bring cursor back") : d.here ? "Bring cursor here" : "Move cursor there");
  panel.jump.onclick = () => run("switch", { id: active || d.main ? null : d.id });
  panel.send.hidden = !reaches(d.id);
  panel.see.hidden = d.here || !d.online || !desk.online;
  panel.actions.hidden = panel.send.hidden && panel.see.hidden;
  // Any other computer can be a screen of the main one, and the main one can be a screen of another.
  const second = desk.second?.id === d.id && desk.second.status, lender = find(desk.second?.of ?? desk.second?.lenders?.[0]);
  panel.extend.hidden = !desk.online || (d.main ? !lender : !d.online || !desk.second?.able);
  panel.extending.checked = Boolean(second);
  say(panel.extendHint, { installing: "Windows is asking for your permission", opening: "Opening" }[second] || `For ${(d.main ? lender : find(desk.id))?.name}`);
  // Another computer can be the main one, and the main one can leave that to the only other one.
  const others = computers().filter((c) => c.id !== d.id && c.online);
  panel.lead.hidden = !desk.online || (d.main ? !others.length : !d.online);
  panel.leading.checked = Boolean(d.main);
  panel.leading.disabled = d.main && others.length > 1;
  panel.leading.onchange = () => run("set_main", { id: d.main ? others[0].id : d.id });
  panel.colour.show(d.look);
  if (d.main) return;
  for (const [key, bar] of Object.entries(panel.speeds)) bar.show(d[key] ?? 1);
  for (const [key, box] of Object.entries(panel.options)) box.checked = d[key];
}

/** How quickly the selected computer answers. The time between the main one and this one is the same from both ends. */
function renderPace(d) {
  if (d?.main || d?.here) {
    const [one, other] = [find(state.id), find(desk.id)];
    d = d.main && one.main ? null : { name: d.main ? other.name : one.name, delays: one.delays };
  }
  const delays = d?.delays || [], was = $("pace").hidden;
  $("pace").hidden = !delays.length;
  if (!delays.length) return;
  const ms = (v) => (v < 10 ? Number(v.toFixed(1)) : Math.round(v));
  $("pace-now").textContent = ms(delays.at(-1)) + " ms";
  say($("pace-name"), d.name);
  $("pace-range").textContent = `${ms(Math.min(...delays))} to ${ms(Math.max(...delays))} ms`;
  drawTrend($("pace-graph"), delays, Math.max(12, delays.length));
  if (was && entered) reveal([$("pace")]);
}

function buildPanel(d) {
  const set = (key, value) => run("set_device", { id: d.id, key, value });
  const option = (key) => el("input", { type: "checkbox", className: "switch", id: key, onchange: (e) => set(key, e.target.checked) });
  if (d.main) return buildMainPanel(d);
  /** A bar for how fast something is: its line, and what puts the bar where it should be. */
  const speed = (key, name, max) => {
    const number = el("span", { className: "soft", ariaHidden: "true" });
    const draw = () => { number.textContent = Math.round(bar.value * 100) + "%"; fill(bar); };
    const bar = el("input", { type: "range", id: `mouse-${key}`, min: 0.25, max, step: 0.05, oninput: draw, onchange: () => set(key, Number(bar.value)) });
    const show = (now) => { if (document.activeElement !== bar) { bar.value = now; draw(); } };
    show(d[key] ?? 1);
    return { show, line: el("label", { className: "bar", hidden: d[key] === undefined }, name, bar, number) };
  };
  panel = {
    ...panelTop(d), speeds: { speed: speed("speed", "Cursor speed", 3), scroll_speed: speed("scroll_speed", "Scroll speed", 5) },
    options: { swap_ctrl_meta: option("swap_ctrl_meta"), invert_scroll: option("invert_scroll") },
  };
  $("panel").replaceChildren(panel.hero, panel.jump, panel.actions,
    el("div", { className: "rows lines" }, ...panel.colour.nodes,
      ...foldLine("mouse-keys", "Mouse and keys", el("div", { className: "under" },
        ...Object.values(panel.speeds).map((one) => one.line),
        el("label", {}, `Swap Ctrl and ${{ macos: "Cmd", windows: "Windows key" }[d.os] || "Cmd or Windows key"}`, panel.options.swap_ctrl_meta),
        el("label", {}, "Reverse scrolling", panel.options.invert_scroll))), panel.lead, panel.extend),
    d.here ? "" : el("button", {
      id: "forget", className: "plain danger", textContent: "Remove computer",
      onclick: () => confirmAction(`Remove ${panel.name.textContent}?`,
        "It will disconnect now. To use it again, you will need a new code.",
        `Remove ${panel.name.textContent}`, () => run("forget_device", { id: d.id })),
    }));
}

let deskOrb; // the ball of colour in the panel. Its colours melt into those of the next computer

/** What the panel of every computer has. */
function panelTop(d) {
  deskOrb ||= new Orb(11);
  deskOrb.node.onpointerdown = (e) => deskOrb.press(e);
  const top = {
    id: d.id, main: d.main, here: d.here, os: d.os, colour: colourLine(d.id || "own", (look) => run("set_look", { id: d.id, look })),
    orb: deskOrb, name: el("b"), about: el("span", { className: "soft" }), jumpText: el("span"),
    jump: el("button", { id: "switch", className: "dark" }),
    send: el("button", { id: "send", className: "white", onclick: () => chooseFiles(d.id) }, icon("file"), "Send files"),
    extending: el("input", { type: "checkbox", className: "switch", id: "extend", onchange: (e) => run("set_second_screen", { id: d.id, on: e.target.checked }) }),
    extendHint: el("span", { className: "soft" }),
    leading: el("input", { type: "checkbox", className: "switch", id: "lead" }),
    see: el("button", { id: "see", className: "white", onclick: () => seeScreen(d.id) }, icon("eye"), "See screen"),
  };
  top.actions = el("div", { className: "two" }, top.send, top.see);
  top.extend = el("label", { className: "extend" }, el("span", {}, "Second screen", top.extendHint), top.extending);
  top.lead = el("label", { className: "extend" }, el("span", {}, "Main computer",
    el("span", { className: "soft", textContent: "Its mouse and keys work on all" })), top.leading);
  top.hero = el("div", { className: "hero" }, top.orb.node, el("div", { className: "label" }, top.name, top.about));
  top.jump.append(top.jumpText, icon("right"));
  return top;
}

/** The computer with the mouse and keyboard has nothing to set about its own cursor. */
function buildMainPanel(d) {
  panel = panelTop(d);
  $("panel").replaceChildren(panel.hero, panel.jump, panel.actions,
    el("div", { className: "rows lines" }, ...panel.colour.nodes, panel.lead, panel.extend),
    d.here ? "" : el("button", { id: "forget", className: "plain danger", textContent: "Remove computer", onclick: () => forgetHost(d) }));
}

function forgetHost(h) {
  confirmAction(`Remove ${h.name}?`, "It can no longer control this computer. To use it again, you will need a new code.",
    `Remove ${h.name}`, () => run("forget_host", { id: h.id }));
}

/* Guest: connecting to a main computer */

let adding = false; // whether the page is for connecting to another one

let filled = ""; // the address that was put in the form without being asked

const RINGS = () => el("div", { className: "rings", ariaHidden: "true" }, el("i"), el("i"), el("i"), el("b"));
const SEARCHING = "Looking for this computer on the network.";

function renderGuest() {
  const paired = state.hosts.length > 0, form = adding || !paired;
  $("hosts").hidden = $("main-title").hidden = form;
  $("pair-page").hidden = !form;
  const online = state.hosts.some((h) => h.online);
  $("main-title").firstElementChild.textContent = state.hosts.length > 1 ? "Your main computers" : "Your main computer";
  say($("main-hint"), online ? "Move its cursor off the edge of its screen to use this one."
    : "Open Rybbon on it, and the two connect by themselves.");
  keep($("hosts"), state.hosts, () => state.hosts.map((h) => {
    const looking = !h.online && (!h.status || h.status === SEARCHING);
    const tile = el("div", {},
      looking ? RINGS() : null,
      el("div", { className: "label" }, el("b", { textContent: looking ? `Looking for ${h.name}` : h.name }),
        looking ? null : el("span", { textContent: h.online ? "Connected" : h.status })),
        el("div", { className: "actions" },
          h.online ? el("button", { id: "send-" + h.id, className: "solid", textContent: "Send files", onclick: () => chooseFiles(h.id) }) : null,
          el("button", {
            id: "forget-" + h.id, className: "plain", textContent: "Remove computer",
            onclick: () => forgetHost(h),
          })));
    putOn(tile, "tile aura", h.online || looking ? h.look : "offline", true);
    tile.dataset.id = h.id;
    acceptFiles(tile, h.online ? h.id : null);
    return tile;
  }));
  for (const tile of $("hosts").children) tile.classList.toggle("selected", state.hosts.length > 1 && tile.dataset.id === selected);
  $("stop-adding").hidden = !paired;
  $("pair-title").textContent = paired ? "Connect to another computer" : "Connect to your main computer";
  $("found").hidden = !state.found.length;
  // With one computer nearby, only the code is left to enter.
  const only = state.found.length === 1 ? state.found[0].address : "";
  if (only && only !== filled && !$("address").value && document.activeElement !== $("address")) $("address").value = filled = only;
  say($("searching-text"), state.found.length ? `Found ${state.found[0].name}` : "Looking for a computer to connect to");
  keep($("found-list"), state.found, () => state.found.map((f) => {
    const found = el("button", {
      type: "button", id: "use-" + f.id, className: "pill",
      onclick: () => { $("address").value = f.address; $("code").focus(); },
    }, icon("screen"), el("span", { className: "name", textContent: f.name }), el("span", { className: "soft", textContent: f.address }));
    found.dataset.id = f.id;
    return found;
  }));
}

$("pair").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.submitter || e.target.querySelector(".dark");
  $("pair-error").textContent = "";
  button.disabled = true;
  button.textContent = "Connecting";
  try {
    await send("pair", { address: $("address").value, code: $("code").value });
    e.target.reset();
    adding = false;
  } catch (error) {
    $("pair-error").textContent = error.message;
    const field = $("address").value.trim() ? $("code") : $("address");
    field.setAttribute("aria-invalid", "true");
    setTimeout(() => { field.focus(); field.select(); }); // once refresh() has drawn
  }
  button.disabled = false;
  button.textContent = "Connect";
  refresh();
};
$("pair").oninput = () => {
  $("pair-error").textContent = "";
  for (const field of [$("address"), $("code")]) field.removeAttribute("aria-invalid");
};

/* What a page shows while there is no computer to use it with */

function renderEmpty(node, use) {
  const away = peers(), names = away.map((p) => p.name).join(" or ");
  const text = away.length ? `${names} ${away.length === 1 ? "is" : "are"} not connected` : use;
  keep(node, [text, away.length], () => [el("p", {}, el("b", { textContent: text }),
    away.length ? el("span", { className: "soft", textContent: "Open Rybbon there, and the two connect by themselves." }) : null),
    away.length ? null : el("button", { id: node.id + "-add", className: "dark", onclick: () => { show("desk"); if (desk) run("start_pairing"); } },
      desk ? "Add computer" : "Connect to your main computer")].filter(Boolean));
}

/* Files */

let pickFor = null;

function chooseFiles(id) {
  pickFor = id;
  $("picker").value = "";
  $("picker").click();
}

/** Send files, and folders as { name, files: [path inside it, File or null for an empty folder] }. */
async function sendFiles(id, items) {
  if (items.length) show("files");
  for (const item of items) {
    const query = new URLSearchParams({ to: id, name: item.name }), before = new Set(state.transfers.map((t) => t.id));
    let body = item;
    if (item.files) {
      query.set("folder", 1);
      const list = new Blob([JSON.stringify(item.files.map(([path, file]) => [path, file ? file.size : 0]))]);
      const length = new DataView(new ArrayBuffer(4));
      length.setUint32(0, list.size);
      body = new Blob([length, list, ...item.files.map(([, file]) => file).filter(Boolean)]);
    }
    try {
      await request("send?" + query, { method: "POST", body });
    } catch (e) {
      // A send that ends midway also shows in the list with its reason.
      await refresh();
      const ended = state.transfers.find((t) => !before.has(t.id) && !t.incoming && t.name === item.name);
      if (ended?.status === "stopped") break; // and what waits behind it does not start
      if (ended?.status !== "failed") toast(e.message);
    }
  }
  refresh();
}

async function chooseFolder(id) {
  try {
    const { browser } = await request("folder?" + new URLSearchParams({ to: id }), { method: "POST" });
    if (!browser) return refresh();
  } catch (e) {
    return toast(e.message);
  }
  pickFor = id;
  $("folder-picker").value = "";
  $("folder-picker").click();
}

const MAX_FILES = 20000; // in one folder

/** Everything inside a dropped folder. */
async function readFolder(folder) {
  const files = [];
  const read = async (entry, at) => {
    if (!entry.isDirectory) {
      if (entry.name !== ".DS_Store") files.push([at + entry.name, await new Promise((yes, no) => entry.file(yes, no))]);
      if (files.length > MAX_FILES) throw new Error("That folder has too many files. Compress it first.");
      return;
    }
    const inside = entry === folder ? "" : at + entry.name + "/", reader = entry.createReader();
    let empty = true;
    for (;;) { // it hands out a hundred at a time
      const some = await new Promise((yes, no) => reader.readEntries(yes, no));
      if (!some.length) break;
      empty = false;
      for (const child of some) await read(child, inside);
    }
    if (empty && inside) files.push([inside, null]);
  };
  await read(folder, "");
  return { name: folder.name, files };
}

/** Let files be dropped on node to send them to computer id, or to nobody. */
function acceptFiles(node, id) {
  if (!id) {
    node.ondragover = node.ondragleave = node.ondrop = null;
    return;
  }
  node.ondragover = (e) => { e.preventDefault(); node.classList.add("drop"); };
  node.ondragleave = (e) => { if (!node.contains(e.relatedTarget)) node.classList.remove("drop"); };
  node.ondrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    node.classList.remove("drop");
    // Both have to be read now; they are gone once this returns.
    const items = [...e.dataTransfer.items].filter((item) => item.kind === "file")
      .map((item) => [item.webkitGetAsEntry?.(), item.getAsFile()]);
    Promise.all(items.map(([entry, file]) => (entry?.isDirectory ? readFolder(entry) : file)))
      .then((all) => sendFiles(id, all.filter(Boolean)))
      .catch((error) => toast(error instanceof DOMException ? "That folder could not be read." : error.message));
  };
}

const HOLLOWS = 12, AROUND = 2.36; // in a ring, and how far they are from its middle, in widths of a ball
const rings = new Map(); // computer id -> its ring

/** The hollows for files, in a circle. */
const buildHollows = () => Array.from({ length: HOLLOWS }, (_, i) => {
  const turn = (i / HOLLOWS) * 2 * Math.PI, hollow = el("i");
  hollow.style.translate = [Math.sin(turn), -Math.cos(turn)].map((far) => `calc(var(--file) * ${(far * AROUND).toFixed(4)})`).join(" ");
  return hollow;
});
$("files-none").before(...buildHollows()); // without a computer to send to, the ring is still there, and says why

/** Where a file goes that is sent to that computer: a ring that fills with what went there and what came from there. */
function buildRing(p) {
  const ring = { files: new Map(), last: -1, colour: Math.floor(Math.random() * LOOKS.length), paces: new Map(),
    done: el("span", { className: "dots" }), name: el("b"), pace: el("span", { className: "soft" }) };
  ring.hollows = buildHollows();
  ring.choose = el("div", { className: "choose-files" },
    el("button", { id: "choose-" + p.id, className: "dark", textContent: "Choose files", ariaLabel: `Choose files for ${p.name}` }),
    el("button", { id: "folder-" + p.id, className: "plain", textContent: "Choose folder", ariaLabel: `Choose folder for ${p.name}`,
      onclick: (e) => { e.stopPropagation(); chooseFolder(p.id); } }));
  ring.hold = el("button", { id: "hold-" + p.id, className: "dark", onclick: (e) => { e.stopPropagation(); hold(ring.now); } });
  ring.stop = el("button", { id: "stop-" + p.id, className: "white", textContent: "Stop", onclick: (e) => { e.stopPropagation(); run("stop_transfer", { id: ring.now.id }); } });
  ring.control = el("div", { className: "control-file" }, ring.hold, ring.stop);
  ring.node = el("div", { className: "ring", onclick: () => chooseFiles(p.id) }, ...ring.hollows,
    el("div", { className: "middle" }, ring.done, ring.name, ring.pace, ring.control, ring.choose));
  ring.place = el("div", { className: "ring-place" }, ring.node);
  acceptFiles(ring.node, p.id);
  return ring;
}

/** A ball for a transfer, in the next hollow that is free. What is new flies there: from outside, or from the computer it came from. */
function addFile(ring, t, fresh) {
  let n = ring.last;
  do n = (n + 1) % HOLLOWS; while (ring.hollows[n].firstChild);
  ring.last = n;
  const orb = new Orb(100 * Math.random()), look = LOOKS[(ring.colour += 5) % LOOKS.length]; // so that neighbours differ
  const node = el("div", { className: "file", title: t.name }, orb.node, icon(signOf(t)));
  ring.files.set(t.id, { orb, node, look });
  ring.hollows[n].append(node);
  if (!fresh || still.matches) return;
  const turn = (n / HOLLOWS) * 2 * Math.PI, far = ring.node.offsetWidth * (t.incoming ? -.3 : .25);
  node.animate([{ translate: `${Math.sin(turn) * far}px ${-Math.cos(turn) * far}px`, scale: .3, opacity: 0 }, {}], { duration: 900, easing: GLIDE });
}
const PICTURE = /\.(jpe?g|png|gif|webp|heic|heif|avif|tiff?|bmp|svg|mov|mp4|m4v|mkv|webm)$/i;
const signOf = (t) => (t.files !== null ? "folder" : PICTURE.test(t.name) ? "picture" : "file");

function renderRing(ring, p) {
  // A transfer knows the name of the other computer only.
  const list = state.transfers.filter((t) => t.peer === p.name).slice(0, HOLLOWS), fresh = ring.filled && page === "files";
  for (const [id, file] of ring.files) {
    if (list.some((t) => t.id === id)) continue;
    file.orb.remove();
    file.node.remove();
    ring.files.delete(id);
    ring.paces.delete(id);
  }
  for (const t of [...list].reverse()) {
    if (!ring.files.has(t.id)) addFile(ring, t, fresh);
    const file = ring.files.get(t.id), done = t.size ? t.moved / t.size : 0;
    file.orb.wear(t.status === "failed" || t.status === "stopped" ? "offline" : file.look, null);
    file.node.classList.toggle("moving", t.status === "active");
    file.node.classList.toggle("paused", Boolean(t.paused));
    file.node.style.setProperty("--done", done.toFixed(3));
    if (file.status === "active" && t.status === "done") file.orb.press();
    file.status = t.status;
    const open = t.incoming && t.status === "done";
    file.node.classList.toggle("opens", open);
    file.node.onclick = open ? (e) => { e.stopPropagation(); run("reveal", { id: t.id }); } : null;
  }
  ring.filled = true;
  let next = ring.last;
  for (let i = 0; i < HOLLOWS; i++) if (!ring.hollows[next = (next + 1) % HOLLOWS].firstChild) break;
  ring.hollows.forEach((hollow, i) => hollow.classList.toggle("next", i === next && !hollow.firstChild));

  const t = ring.now = list.find((one) => one.status === "active" && !one.paused) || list.find((one) => one.status === "active");
  ring.done.hidden = ring.pace.hidden = ring.control.hidden = !t;
  ring.choose.hidden = Boolean(t);
  say(ring.name, t ? t.name : p.name);
  if (!t) return;
  drawDots(ring.done, Math.floor((t.size ? t.moved / t.size : 0) * 100) + "%");
  say(ring.hold, t.paused ? "Continue" : "Pause");
  const speed = paceOf(ring, t), way = t.incoming ? "Receiving" : "Sending";
  ring.pace.textContent = t.paused ? "Paused" : speed ? `${fileSize(speed)} a second, ${timeLeft((t.size - t.moved) / speed)}` : way;
}

/** How many bytes a second a transfer moves, evened out a little. */
function paceOf(ring, t) {
  const now = performance.now(), seen = ring.paces.get(t.id);
  if (!seen || t.paused) ring.paces.set(t.id, { moved: t.moved, time: now, speed: 0 });
  else if (now - seen.time > 400 && t.moved > seen.moved) {
    const speed = ((t.moved - seen.moved) / (now - seen.time)) * 1000;
    Object.assign(seen, { moved: t.moved, time: now, speed: seen.speed ? seen.speed * .6 + speed * .4 : speed });
  }
  return seen?.speed || 0;
}

function timeLeft(seconds) {
  return seconds < 60 ? `${Math.max(1, Math.round(seconds))} s left` : `${Math.round(seconds / 60)} min left`;
}

function fileSize(bytes) {
  const units = ["bytes", "KB", "MB", "GB", "TB"];
  let n = 0;
  while (bytes >= 1000 && n < units.length - 1) { bytes /= 1000; n++; }
  return `${n && bytes < 10 ? bytes.toFixed(1) : Math.round(bytes)} ${units[n]}`;
}

const hold = (t) => run("pause_transfer", { id: t.id, on: !t.paused });

function renderFiles() {
  const online = peers().filter((p) => p.online);
  for (const [id, ring] of rings) {
    if (online.some((p) => p.id === id)) continue;
    for (const { orb } of ring.files.values()) orb.remove();
    rings.delete(id);
  }
  for (const p of online) if (!rings.has(p.id)) rings.set(p.id, buildRing(p));
  keep($("drops"), online.map((p) => p.id), () => online.map((p) => {
    const { place } = rings.get(p.id);
    place.dataset.id = p.id;
    return place;
  }));
  for (const p of online) renderRing(rings.get(p.id), p);
  $("drops").hidden = !online.length;
  $("files-away").hidden = Boolean(online.length);
  renderEmpty($("files-none"), "Connect a computer to send files to it");
  say($("files-hint"), online.length ? "Drop files or folders into the ring, or press it to choose some. They arrive in Downloads."
    : "Send files and folders between your computers. They arrive in Downloads.");

  const list = state.transfers;
  $("transfers").hidden = $("clear-transfers").hidden = !list.length;
  $("no-transfers").hidden = Boolean(list.length);
  keep($("transfers"), list.map((t) => [t.id, t.status, t.paused]), () => list.map((t) => {
    const item = el("li", {}, icon(signOf(t)),
      el("div", {}, el("b", { textContent: t.name, title: t.name }), el("span", { className: "soft" }),
        t.status === "active" ? el("progress", { max: t.size || 1, ariaLabel: t.name }) : null),
      t.incoming && t.status === "done"
        ? el("button", { id: "reveal-" + t.id, className: "plain", onclick: () => run("reveal", { id: t.id }) }, t.files === null ? "Show file" : "Show folder", icon("out"))
        : t.status === "active" ? el("span", { className: "control-file" },
          el("button", { id: "row-hold-" + t.id, className: "key", title: t.paused ? "Continue" : "Pause", ariaLabel: `${t.paused ? "Continue" : "Pause"} ${t.name}`,
            onclick: () => hold(t) }, icon(t.paused ? "play" : "pause")),
          el("button", { id: "row-stop-" + t.id, className: "key", title: "Stop", ariaLabel: `Stop ${t.name}`, onclick: () => run("stop_transfer", { id: t.id }) }, icon("close")))
        : badge({ done: "Sent", failed: "Failed", stopped: "Stopped" }[t.status]));
    item.dataset.id = t.id;
    if (t.status !== "active") reveal([item.lastChild], 10);
    return item;
  }));
  list.forEach((t, i) => {
    const item = $("transfers").children[i];
    const ended = t.status === "failed" || t.status === "stopped";
    const detail = ended ? t.error : t.status === "active"
      ? `${t.paused ? "Paused. " : ""}${fileSize(t.moved)} of ${fileSize(t.size)}` : fileSize(t.size);
    const count = t.files === null ? "" : t.files === 1 ? "1 file, " : `${t.files.toLocaleString()} files, `;
    item.querySelector(".soft").textContent = `${t.paused || (t.status === "stopped" && t.error !== "Stopped.") ? "" : `${t.incoming ? "From" : "To"} ${t.peer}. `}${t.status === "done" ? count : ""}${detail}`;
    if (t.status === "active") item.querySelector("progress").value = t.moved;
  });
}

/* Sound */

const ROUTES = {
  sound: { title: "Listen", from: "Playing on", to: "Heard on",
    hint: "Plays through whatever the second one uses: earphones or speakers." },
  mic: { title: "Microphone", from: "Microphone on", to: "Used on",
    hint: "For calls and recordings on the second one." },
};
const cards = {};

const WAVES_EVERY = 60; // milliseconds between looks at the sound
const heard = { sound: new Sound(), mic: new Sound() };
let following = false;

/** Listen to both routes, for as long as sound is live and this page is open. The balls of colour move to it. */
function followSound() {
  if (following) return;
  following = true;
  let asked = 0, asking = false;
  const listen = async () => {
    asking = true;
    try {
      const waves = await request("waves");
      for (const name of Object.keys(heard)) if (heard[name].playing) heard[name].hear(waves[name]);
    } catch { /* refresh() reports it */ }
    asking = false;
  };
  const step = () => {
    const time = performance.now();
    following = !lowPower() && !resting() && page === "sound" && Object.values(heard).some((sound) => sound.playing);
    if (!asking && following && time - asked >= WAVES_EVERY) { asked = time; listen(); }
    for (const sound of Object.values(heard)) if (sound.playing) { sound.ease(); sound.ease(); }
    if (following) setTimeout(step, 33); // as often as the balls are drawn
  };
  step();
}
wakes[2] = () => Object.values(heard).some((sound) => sound.playing) && followSound();

/** One route: a ball of colour for each end, a button between them that swaps them, and its settings. */
function routeCard(name) {
  const text = ROUTES[name];
  const change = (changes) => run("set_sound", { name, changes });
  const end = (side) => {
    const label = el("b"), pick = el("select", { ariaLabel: text[side], onchange: (e) => change({ [side]: e.target.value }) });
    const orb = new Orb((name === "mic" ? 31 : 11) + (side === "to" ? 7.3 : 0), side === "to" ? 200 : 0); // a sound reaches the second one later
    orb.node.onpointerdown = (e) => orb.press(e);
    const tile = el("div", { className: "end ball" }, orb.node,
      el("div", { className: "label" }, el("span", { className: "soft", textContent: text[side] }), el("span", { className: "name" }, label, icon("down"), pick)));
    return { tile, label, pick, orb };
  };
  const card = { from: end("from"), to: end("to"), status: badge(""), number: el("span", { className: "dots" }) };
  card.on = el("input", { type: "checkbox", className: "switch", id: name + "-on", onchange: (e) => change({ on: e.target.checked }) });
  card.keep = el("input", { type: "checkbox", className: "switch", id: name + "-keep", onchange: (e) => change({ keep: e.target.checked }) });
  card.volume = el("input", { type: "range", id: name + "-volume", min: 0, max: 1, step: 0.01,
    oninput: () => card.showVolume(), onchange: () => change({ volume: Number(card.volume.value) }) });
  card.showVolume = () => { drawDots(card.number, Math.round(card.volume.value * 100) + "%"); fill(card.volume); };
  card.swap = el("button", { className: "swap", id: name + "-swap", ariaLabel: "Swap the two computers", title: "Swap",
    onclick: () => { card.turns = (card.turns || 0) + 1; card.swap.firstChild.style.rotate = card.turns * 180 + "deg"; change({ from: card.route.to }); } },
    icon("swap"));
  card.note = el("p", { className: "soft" });
  card.help = el("button", { className: "dark", id: name + "-help" });
  card.about = el("button", { className: "plain", id: name + "-about" });
  card.output = el("select", { id: name + "-output", ariaLabel: "Play its sound through" });
  card.outputBox = el("span", { className: "select" }, card.output, icon("down"));
  card.trouble = el("div", { className: "trouble" }, card.note, card.outputBox, el("div", { className: "row" }, card.help, card.about));
  card.device = el("select", { id: name + "-device", onchange: (e) => change({ device: e.target.value }) });
  card.keepRow = el("label", {}, el("span"), card.keep);
  card.follow = el("input", { type: "checkbox", className: "switch", id: name + "-follow", onchange: (e) => change({ follow: e.target.checked }) });
  card.found = el("span", { className: "soft" });
  card.followRow = el("label", {}, el("span", {}, "Follow my earphones", card.found), card.follow);
  card.own = el("select", { id: name + "-own", onchange: (e) => {
    const [id, own] = e.target.value ? JSON.parse(e.target.value) : [];
    change({ own: { id, name: own } });
  } });
  card.ownRow = el("label", {}, "My earphones", el("span", { className: "select" }, card.own, icon("down")));
  card.node = el("section", { className: "card route" },
    el("div", { className: "row" }, el("h2", { textContent: text.title }), card.status),
    el("p", { className: "soft", textContent: text.hint }),
    el("div", { className: "ends orbs" }, card.from.tile, card.swap, card.to.tile),
    card.trouble,
    el("div", { className: "rows" },
      el("label", {}, name === "mic" ? "Share the microphone" : "Share the sound", card.on),
      ...(name === "mic"
        ? [el("label", {}, "Device", el("span", { className: "select" }, card.device, icon("down")))]
        : [card.followRow, card.ownRow, card.keepRow])),
    el("div", { className: "volume" },
      el("div", { className: "row" }, el("label", { htmlFor: name + "-volume", textContent: "Volume" }), card.number), card.volume));
  return card;
}

/** What following the earphones does, or where they are now. */
function foundEarphones(view) {
  if (!view.sound.follow) return "The sound moves to where you plug them in";
  const online = view.computers.filter((c) => c.online && c.outputs);
  const old = online.find((c) => !c.outputs.earphones), worn = online.filter((c) => c.outputs.earphones?.length);
  if (worn.length) return `Found on ${worn.map((c) => c.name).join(" and ")}`;
  return old ? `Update Rybbon on ${old.name} to use this` : view.own ? "None found. Choose yours below" : "None found right now";
}

/** Where the system takes earphones for speakers, they can be pointed out by hand. */
function renderOwn(card, view) {
  const online = view.computers.filter((c) => c.online && c.outputs?.earphones), own = Object.entries(view.own || {});
  const there = ([id, name]) => find(id)?.outputs.others.includes(name), find = (id) => online.find((c) => c.id === id);
  card.ownRow.hidden = !view.own || !view.sound.follow || !online.length || (!own.length && online.some((c) => c.outputs.earphones.length));
  const line = (id, name) => ({ id: JSON.stringify([id, name]), name: `${name}, ${view.computers.find((c) => c.id === id)?.name}` });
  const chosen = own.find(there) || own[0], choices = online.flatMap((c) => c.outputs.others.map((name) => line(c.id, name)));
  if (chosen && !there(chosen)) choices.push({ ...line(...chosen), name: chosen[1] + " (not connected)" });
  keepOptions(card.own, [{ id: "", name: chosen ? "Automatic" : "Choose" }, ...choices], chosen ? JSON.stringify(chosen) : "");
}

function renderSound() {
  const view = state.sound, ready = Boolean(view && view.computers.length > 1);
  $("sound-none").hidden = ready;
  renderEmpty($("sound-none"), "Connect a computer to listen to it here, or to use its microphone.");
  $("routes").hidden = !ready;
  if (!ready) return;
  for (const name of Object.keys(ROUTES)) {
    if (!cards[name]) {
      cards[name] = routeCard(name);
      $("routes").append(cards[name].node);
    }
    const card = cards[name], route = card.route = view[name];
    const find = (id) => view.computers.find((c) => c.id === id);
    const [from, to] = [find(route.from), find(route.to)];
    for (const [end, computer] of [[card.from, from], [card.to, to]]) {
      say(end.label, computer.name);
      keepOptions(end.pick, view.computers, computer.id);
    }
    const live = route.status === "live";
    say(card.status, { off: "Off", waiting: "Offline", starting: "Connecting", live: "Live" }[route.status] || "Needs attention");
    card.status.classList.toggle("on", live);
    card.on.checked = route.on;
    card.keep.checked = route.keep;
    say(card.keepRow.firstChild, `Keep playing on ${from.name} too`);
    card.follow.checked = Boolean(route.follow);
    card.followRow.hidden = route.follow === undefined; // the main computer has an older version
    if (name === "sound") { say(card.found, foundEarphones(view)); renderOwn(card, view); }
    if (name === "mic") {
      const names = from.microphones || [], chosen = route.device || "";
      const choices = [{ id: "", name: "Automatic" }, ...names.map((n) => ({ id: n, name: n }))];
      if (chosen && !names.includes(chosen)) choices.push({ id: chosen, name: chosen + " (not connected)" });
      keepOptions(card.device, choices, chosen);
    }
    if (document.activeElement !== card.volume) card.volume.value = route.volume;
    card.showVolume();
    renderTrouble(card, name, route, from, to);
    if (heard[name].playing !== live) {
      heard[name] = new Sound();
      heard[name].playing = live;
    }
    for (const [end, computer] of [[card.from, from], [card.to, to]]) {
      end.orb.wear(computer.online ? computer.look : "offline", live ? heard[name] : null);
    }
  }
  if (lowPower()) return;
  if (Object.values(heard).some((sound) => sound.playing)) followSound();
}

/* Camera */

let cam; // its card, once built

function cameraCard() {
  const change = (changes) => run("set_camera", { changes });
  const end = (side, text) => {
    const label = el("b"), pick = el("select", { ariaLabel: text, onchange: (e) => change({ [side]: e.target.value }) });
    const tile = el("div", { className: "end ball" },
      el("div", { className: "label" }, el("span", { className: "soft", textContent: text }), el("span", { className: "name" }, label, icon("down"), pick)));
    return { tile, label, pick };
  };
  cam = { from: end("from", "Camera on"), to: end("to", "Used on"), pair: new Pair(), status: badge(""), help: el("p", { className: "soft" }) };
  cam.on = el("input", { type: "checkbox", className: "switch", id: "camera-on", onchange: (e) => change({ on: e.target.checked }) });
  cam.device = el("select", { id: "camera-device", onchange: (e) => change({ device: e.target.value }) });
  $("camera-ends").append(cam.pair.node, cam.from.tile, cam.to.tile);
  $("camera-side").append(
    el("div", { className: "row" }, cam.status),
    el("div", { className: "rows" },
      el("label", {}, "Share the camera", cam.on),
      el("label", {}, "Device", el("span", { className: "select" }, cam.device, icon("down")))),
    cam.help);
}

function renderCamera() {
  const view = desk?.online ? desk.camera : null;
  $("camera").hidden = !view;
  $("camera-none").hidden = Boolean(view);
  if (desk?.online && desk.devices.length && peers().some((p) => p.online)) {
    keep($("camera-none"), "kinds", () => [el("p", { textContent: "This works from a Mac to a Windows PC. Connect one of each, with the newest Rybbon on both." })]);
  } else renderEmpty($("camera-none"), "Connect a computer to use the camera of a Mac on a Windows PC.");
  if (!view) return;
  if (!cam) cameraCard();
  const [from, to] = [find(view.from), find(view.to)];
  for (const [end, computer, able] of [[cam.from, from, view.givers], [cam.to, to, view.takers]]) {
    const choices = able.map(find).filter(Boolean);
    end.tile.classList.toggle("only", choices.length < 2);
    say(end.label, computer.name);
    end.pick.disabled = choices.length < 2;
    keepOptions(end.pick, choices, computer.id);
  }
  const names = view.names, chosen = view.device;
  const devices = [{ id: "", name: "Automatic" }, ...names.map((n) => ({ id: n, name: n }))];
  if (chosen && !names.includes(chosen)) devices.push({ id: chosen, name: chosen + (names.length ? " (not connected)" : "") });
  keepOptions(cam.device, devices, chosen);
  cam.on.checked = view.on;

  const trouble = view.status === "failed" ? view.detail : "";
  say(cam.status, trouble ? "Needs attention" : { off: "Off", waiting: "Offline", starting: "Connecting", ready: "Ready", live: `Live on ${to.name}` }[view.status]);
  cam.status.classList.toggle("on", !trouble && view.status === "live");
  say(cam.help, trouble || (view.status === "live" ? `A program on ${to.name} is using it.`
    : `Choose Rybbon Camera in a call on ${to.name}. It is only on while used there.`));
  cam.help.classList.toggle("error", Boolean(trouble));
  cam.pair.wear([from, to].map((c) => (c.lit ? c.look : "offline")), view.status === "live");
}

function keepOptions(pick, computers, chosen) {
  const shows = JSON.stringify(computers.map((c) => [c.id, c.name]));
  if (pick.dataset.drawn !== shows) {
    pick.dataset.drawn = shows;
    pick.replaceChildren(...computers.map((c) => el("option", { value: c.id, textContent: c.name })));
  }
  pick.value = chosen;
}

function renderTrouble(card, name, route, from, to) {
  let note = "", help = null, about = null, others = [];
  const cable = state.cable[{ windows: "win32", macos: "darwin" }[to.os]];
  if (route.status === "driver" && cable) {
    const read = () => run("get_cable", { os: to.os }), setup = to.id === state.id ? state.cable_setup : null;
    const why = `Other programs can only use a shared microphone through ${cable[0]}`;
    if (setup === "installing") note = `Installing ${cable[0]}. Windows asks whether that is allowed.`;
    else if (setup === "restart") note = `${cable[0]} is installed. Restart this PC to finish.`;
    else if (setup) {
      note = `${why}. It comes with Rybbon and is made by VB-Audio, who accept donations for it.`;
      help = [`Install ${cable[0]}`, () => run("install_cable")];
      about = [`About ${cable[0]}`, read];
    } else if (to.id !== state.id && to.os === "windows") {
      note = `${why}. Open the Sound page of Rybbon on ${to.name} to install it.`;
      about = [`About ${cable[0]}`, read];
    } else if (to.os === "macos") {
      note = `${why}, which is free. On ${to.name}, download BlackHole 2ch, open the file, follow its steps and restart the Mac.`;
      help = [`Get ${cable[0]}`, read];
    } else {
      note = `${why}, which is free. Install it and restart this PC.`;
      help = [`Get ${cable[0]}`, read];
    }
  } else if (name === "mic" && route.on && to.online && to.outputs?.leaks) {
    others = to.outputs.others;
    note = `People also hear everything ${to.name} plays, because its main sound output is the virtual cable. `
      + (others.length ? "Choose where its sound should come out instead:"
        : `It has no other output. Connect speakers, headphones or a screen with sound to ${to.name}, then choose them here.`);
    if (others.length) help = ["Use this output", () => run("set_output", { id: to.id, name: card.output.value })];
  } else if (route.detail) {
    note = route.detail;
  } else if (route.status === "waiting") {
    note = `Starts as soon as ${from.online ? to.name : from.name} is connected.`;
  } else if (route.status === "live" && name === "mic" && cable) {
    note = `In your call or recording program on ${to.name}, choose ${cable[3]} as the microphone.`;
  } else if (route.status === "live" && from.os === "macos") {
    note = `Hearing nothing? On ${from.name}, allow Rybbon under System Settings, Privacy & Security, Screen & System Audio Recording.`;
  }
  const appears = note && card.trouble.hidden;
  card.trouble.hidden = !note;
  card.note.textContent = note;
  card.outputBox.hidden = !others.length;
  if (others.length) keepOptions(card.output, others.map((n) => ({ id: n, name: n })),
    others.includes(card.output.value) ? card.output.value : others[0]);
  card.help.hidden = !help;
  if (help) [card.help.textContent, card.help.onclick] = help;
  card.about.hidden = !about;
  if (about) [card.about.textContent, card.about.onclick] = about;
  card.help.parentNode.hidden = !help && !about;
  if (appears) reveal([card.trouble]);
}

/* Scenes */

let editing; // the scene in the panel at the side
let parts; // the controls of that panel, and the scene they are for
const orbs = new Map(); // each scene has a ball of colour, which stays the same while its tile is made anew

const said = (value) => JSON.stringify(value ?? null);

/** Every way sound can go between two computers. */
const ways = (say, short) => computers().flatMap((from) => computers().filter((to) => to.id !== from.id)
  .map((to) => [{ on: true, from: from.id, to: to.id }, (computers().length > 2 ? say : short)(from.name, to.name)]));

/** What a part of a scene can be set to. The first choice leaves it out of the scene. */
const CHOICES = {
  sound: ["Listen", () => [[{ on: false }, "Off"], ...ways((from, to) => `${from} on ${to}`, (from, to) => `Heard on ${to}`)]],
  mic: ["Microphone", () => [[{ on: false }, "Off"], ...ways((from, to) => `${from}, used on ${to}`, (from) => `From ${from}`)]],
};

/** A part of a scene, written as the list above writes it. */
function choice(value) {
  if (!value) return "";
  return said(value.on ? { on: true, from: value.from, to: value.to } : { on: false });
}

/** What a scene does, in a few words. */
function describe({ sets }) {
  const name = (id) => find(id)?.name || "a removed computer", facts = [];
  if (sets.sound?.on) facts.push(`${name(sets.sound.from)} heard on ${name(sets.sound.to)}`);
  if (sets.mic?.on) facts.push(`${name(sets.mic.from)} microphone`);
  return facts.join(". ") || (sets.sound || sets.mic ? "Sharing off" : "Changes nothing yet");
}

function renderScenes() {
  const list = desk?.scenes || [], ready = Boolean(desk?.devices.length);
  $("scenes-none").hidden = ready;
  renderEmpty($("scenes-none"), "Connect a computer to set where sound and the microphone go in one press.");
  $("scenes").hidden = !ready;
  for (const [id, orb] of orbs) if (!list.some((s) => s.id === id)) { orb.remove(); orbs.delete(id); }
  if (!list.some((s) => s.id === editing)) editing = (list.find((s) => s.id === desk?.scene) || list[0])?.id;
  if (ready) {
    keep($("scenes"), [list.map((s) => [s.id, s.name, s.look, describe(s)]), desk.scene, desk.online], () => [
      ...list.map(sceneTile),
      el("button", { id: "add-scene", className: "tile new", disabled: !desk.online, onclick: addScene }, el("span", { className: "orb" }, icon("plus")),
        el("div", { className: "label" }, el("b", { textContent: "New scene" }), el("span", { textContent: "Starts with the sound as it is now" }))),
    ]);
  }
  renderScene(ready ? list.find((s) => s.id === editing) : null);
}

function sceneTile(s) {
  const on = s.id === desk.scene, use = () => useScene(on ? null : s.id);
  if (!orbs.has(s.id)) orbs.set(s.id, new Orb(40 + 40 * Math.random()));
  const orb = orbs.get(s.id);
  const tile = el("div", { className: `tile opens${on ? " selected" : ""}`, onclick: use }, orb.node,
    el("div", { className: "label" }, el("b", { textContent: s.name }), el("span", { textContent: describe(s) })), on ? badge("On", true) : "",
    el("div", { className: "more" }, el("div", {},
      el("button", { id: "use-" + s.id, className: on ? "white" : "dark", textContent: on ? "Turn off" : "Turn on", ariaLabel: `Turn ${on ? "off" : "on"} ${s.name}`,
        onclick: (e) => { e.stopPropagation(); use(); } }),
      el("button", { id: "edit-" + s.id, className: "white", textContent: "Edit", ariaLabel: `Edit ${s.name}`,
        onclick: (e) => { e.stopPropagation(); editing = s.id; renderScenes(); } }))));
  tile.dataset.id = s.id;
  orb.wear(s.look, null);
  return tile;
}

function useScene(id) {
  if (id) editing = id;
  return run("use_scene", { id });
}

async function addScene() {
  const id = "s" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  editing = id;
  await run("add_scene", { id });
  if (parts?.id === id) parts.name.select();
}

function renderScene(s) {
  const was = parts?.id;
  $("scene").hidden = !s;
  if (!s) return (parts = null);
  if (was !== s.id) {
    buildScene(s);
    if (entered) reveal($("scene").children);
  }
  const on = s.id === desk.scene, { sets } = s;
  if (document.activeElement !== parts.name) parts.name.value = s.name;
  parts.on.checked = on;
  parts.colour.show(s.look);
  for (const [part, [, choices]] of Object.entries(CHOICES)) {
    const options = [["", "Leave as it is"], ...choices().map(([value, text]) => [said(value), text])], chosen = choice(sets[part]);
    if (!options.some(([value]) => value === chosen)) options.push([chosen, "A removed computer"]);
    keepOptions(parts.picks[part], options.map(([id, name]) => ({ id, name })), chosen);
  }
  for (const control of $("scene").querySelectorAll("button, input, select")) control.disabled = !desk.online;
}

function buildScene({ id }) {
  const change = (changes) => run("change_scene", { id, changes }), now = () => desk.scenes.find((s) => s.id === id);
  const pick = (part) => el("select", { id: "scene-" + part, onchange: (e) => change({ [part]: JSON.parse(e.target.value || "null") }) });
  parts = {
    id, colour: colourLine(id, (look) => change({ look }), []), on: el("input", { type: "checkbox", className: "switch", id: "scene-on", ariaLabel: "Use this scene", onchange: (e) => useScene(e.target.checked ? id : null) }),
    name: el("input", { id: "scene-name", maxLength: 40, ariaLabel: "Name", title: "Rename", onkeydown: (e) => { if (e.key === "Enter") e.target.blur(); }, onchange: (e) => change({ name: e.target.value }) }),
    picks: Object.fromEntries(Object.keys(CHOICES).map((part) => [part, pick(part)])),
  };
  const row = (part) => el("label", {}, CHOICES[part][0], el("span", { className: "select" }, parts.picks[part], icon("down")));
  $("scene").replaceChildren(
    el("div", { className: "row" }, parts.name, parts.on),
    el("div", { className: "rows lines" }, ...parts.colour.nodes, ...Object.keys(CHOICES).map(row)),
    el("button", { id: "scene-remove", className: "plain danger", textContent: "Remove scene",
      onclick: () => confirmAction(`Remove ${now().name}?`, "This cannot be undone.", `Remove ${now().name}`,
        () => run("remove_scene", { id })) }));
}

/* Copied */

const ago = (at) => {
  const minutes = Math.floor((Date.now() / 1000 - at) / 60);
  return minutes < 1 ? "just now" : minutes < 60 ? `${minutes} min ago` : minutes < 1440 ? `${Math.floor(minutes / 60)} h ago`
    : new Date(at * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

function renderCopied() {
  const list = state.copied;
  $("clear-copied").hidden = !list.length;
  $("clips").hidden = !list.length;
  $("no-clips").hidden = Boolean(list.length);
  $("no-clips").textContent = state.clipboard
    ? "Copy some text or an image on any of your computers and it shows up here. The list is emptied when Rybbon closes."
    : "Turn on Share copied text and images in Settings to see what you copy here.";
  keep($("clips"), list.map((c) => [c.id, find(c.from)?.look, find(c.from)?.name]), () => list.map((c) => {
    const from = find(c.from);
    const dot = el("i");
    putOn(dot, "swatch", from?.look);
    const node = el("button", { id: "clip-" + c.id, className: "clip card", onclick: () => copyAgain(c.id) },
      c.text === null ? el("img", { src: "copied/" + c.id, alt: "Copied image", loading: "lazy" })
        : el("span", { className: "words" + (c.text.length < 40 ? " short" : ""), textContent: c.text.trim() }),
      el("span", { className: "origin" }, dot,
        el("span", { className: "soft" }), el("span", { className: "again", textContent: "Copy" })));
    node.dataset.id = c.id;
    return node;
  }));
  if (!$("page-copied").hidden) tellTime();
}

/** How long ago each was copied. Changes by itself, unlike the rest. */
function tellTime() {
  for (const node of $("clips").children) {
    const clip = state.copied.find((c) => c.id === Number(node.dataset.id));
    if (!clip) continue;
    const from = find(clip.from)?.name;
    node.querySelector(".soft").textContent = [from, ago(clip.at)].filter(Boolean).join(", ");
  }
}
setInterval(() => state && page === "copied" && tellTime(), 20000);

async function copyAgain(id) {
  try {
    await send("copy_again", { id });
    toast(peers().some((p) => p.online) ? "Copied. Paste it on any of your computers." : "Copied.");
  } catch (e) {
    toast(e.message);
  }
  refresh();
}

/* Settings */

const OWN = ["clipboard", "share_screen", "auto_update"]; // up to each computer
const SWITCHES = [...OWN, "keep_awake", "lock_together", "stay_full_screen", "ignore_corners", "edge_light"];

function renderShortcuts() {
  const keys = KEYS();
  const lines = [[desk.name, "1"], ...desk.devices.slice(0, 8).map((d, i) => [d.name, String(i + 2)]),
    ["Bring the cursor back", "Esc"], ["Lock the cursor where it is", "0"]];
  keep($("shortcuts"), [keys, lines], () => lines.map(([name, key]) => el("div", { className: "line-row" },
    el("span", { textContent: name }), el("span", { className: "combo" }, ...[...keys, key].map((k) => el("kbd", { textContent: k }))))));
}

function renderUpdate() {
  const u = state.update, others = peers().filter((p) => p.online), busy = u.status !== "idle";
  const names = others.map((p) => p.name).join(" and ");
  const behind = others.filter((p) => p.version !== u.version);
  document.querySelector("[data-page=settings]").classList.toggle("news", Boolean(u.latest));
  say($("update-title"), { downloading: `Getting version ${u.latest}`, installing: `Installing version ${u.latest}` }[u.status]
    || (u.latest ? `Version ${u.latest} is ready` : `Version ${u.version}`));
  say($("update-more"), u.status === "installing" ? "Rybbon restarts in a moment."
    : u.status === "downloading" ? "You can keep working."
    : u.error ? u.error
    : u.latest ? (names ? `Also updates ${names}. Rybbon restarts by itself.` : "Rybbon restarts by itself.")
    : behind.length ? `${behind[0].name} has ${behind[0].version ? "version " + behind[0].version : "an older version"}. Use the same one everywhere.`
    : u.checked ? "This is the newest version." : u.able ? "Rybbon looks for a new one every day." : "");
  $("update-more").classList.toggle("error", Boolean(u.error) && !busy);
  const ready = Boolean(u.latest) && u.able;
  $("update-go").textContent = ready ? "Update now" : u.status === "checking" ? "Checking" : "Check now";
  $("update-go").className = ready ? "dark" : "white";
  $("update-go").disabled = u.status === "checking";
  $("update-go").hidden = u.status === "downloading" || u.status === "installing";
  $("update-go").onclick = () => run(ready ? "update" : "check_updates");
  $("auto-row").hidden = !u.able;
  $("update-progress").hidden = u.status !== "downloading";
  $("update-progress").value = u.progress;
}

const TABS = ["general", "computers", "cursor", "power"];
let tab = "general"; // of the settings

function showTab() {
  if (tab === "cursor" && !desk) tab = "general";
  for (const name of TABS) {
    $("set-" + name).hidden = tab !== name;
    $("tab-" + name).setAttribute("aria-selected", tab === name);
    $("tab-" + name).tabIndex = tab === name ? 0 : -1;
  }
}

function renderPower() {
  const p = state.power, clock = (time) => new Date("2000-01-01T" + time).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const has = Boolean(state.battery), comes = [p.battery && has && `at ${p.below}% battery`, p.schedule && `at ${clock(p.from)}`].filter(Boolean);
  const why = p.why === "hand" ? "Until you turn it off" : p.why === "battery" ? "Until this computer is charging" : p.why === "schedule" ? `Until ${clock(p.to)}`
    : p.refused ? "You turned it off for now" : comes.length ? "Turns on " + comes.join(" or ") : "";
  putOn($("power-tile"), "aura", state.look, true);
  say($("power-title"), p.low ? "Low power is on" : "Low power is off");
  say($("power-why"), why || (has ? `Battery at ${state.battery.percent}%` : "Turn it on whenever you like"));
  $("power-go").textContent = p.low ? "Turn off" : "Turn on now";
  $("power-go").className = p.low ? "white" : "dark";
  $("power-battery-card").hidden = !has;
  for (const key of ["battery", "schedule"]) $("power-" + key).checked = p[key];
  for (const key of ["below", "from", "to"]) if (document.activeElement !== $("power-" + key)) $("power-" + key).value = p[key];
  say($("light-note"), p.low ? "Off here in low power mode" : "Glows on the side where the cursor crosses");
  drawBelow();
}

function drawBelow() {
  fill($("power-below"));
  drawDots($("power-below-value"), $("power-below").value + "%");
}

let ownColour; // the line with it, once built

function renderSettings() {
  showTab();
  renderPower();
  if (document.activeElement !== $("name")) $("name").value = state.name;
  $("appearance").value = state.appearance;
  if (!ownColour) {
    ownColour = colourLine("mine", (look) => run("set_look", { id: null, look }));
    $("own-look").append(...ownColour.nodes);
  }
  const guest = state.role === "guest", main = guest ? desk?.name : "this one";
  for (const node of document.querySelectorAll(".for-desk")) node.hidden = !desk;
  $("main-row").hidden = !guest || !state.hosts.length;
  say($("role-now"), guest ? "Controlled from another computer" : "Plugged into this computer");
  say($("main-name"), state.hosts?.map((h) => h.name).join(", ") || "");
  say($("lock-label"), `Lock them all when I lock ${main}`);
  say($("full-label"), guest ? `Stay on ${main} in full screen apps` : "Stay here in full screen apps");
  ownColour.show(state.look);
  $("autostart").checked = state.autostart;
  // Those are up to each computer. The rest is the same for all of them.
  for (const key of OWN) $(key).checked = state[key];
  if (desk) {
    for (const key of SWITCHES.slice(OWN.length)) $(key).checked = desk[key];
    renderShortcuts();
  }
  renderUpdate();
  if (desk && document.activeElement !== $("delay")) $("delay").value = desk.edge_delay_ms;
  drawDelay();
}

function drawDelay() {
  fill($("delay"));
  drawDots($("delay-value"), $("delay").value, $("delay").value + " milliseconds");
}

const power = (key, value) => run("set_power", { changes: { [key]: value } });
$("power-go").onclick = () => power("on", !state.power.low);
for (const key of ["battery", "schedule"]) $("power-" + key).onchange = (e) => power(key, e.target.checked);
$("power-below").oninput = drawBelow;
$("power-below").onchange = (e) => power("below", Number(e.target.value));
for (const key of ["from", "to"]) {
  const field = $("power-" + key);
  let typing;
  const save = async () => {
    clearTimeout(typing);
    if (field.value && field.value !== state.power[key]) await power(key, field.value);
  };
  // Typing a time passes through others, so wait until it is done.
  field.oninput = () => { clearTimeout(typing); typing = setTimeout(save, 1200); };
  field.onblur = async () => { await save(); field.value = state.power[key]; };
  field.onkeydown = (e) => e.key === "Enter" && field.blur();
}
for (const name of TABS) {
  $("tab-" + name).onclick = () => { if (tab !== name) { tab = name; showTab(); reveal($("set-" + name).children); } };
  $("tab-" + name).onkeydown = (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const there = TABS.filter((one) => desk || one !== "cursor"), step = e.key === "ArrowLeft" ? -1 : 1;
    const other = $("tab-" + there[(there.indexOf(name) + step + there.length) % there.length]);
    other.focus();
    other.click();
  };
}
const setting = (key, value) => run("set_setting", { key, value });
$("name").onchange = (e) => run("set_name", { name: e.target.value });
$("appearance").onchange = (e) => setting("appearance", e.target.value);
$("autostart").onchange = (e) => setting("autostart", e.target.checked);
for (const key of SWITCHES) $(key).onchange = (e) => setting(key, e.target.checked);
$("edge_light").onchange = async (e) => {
  const on = e.target.checked;
  await setting("edge_light", on);
  if (on) send("show_light").catch(() => {}); // here, to see what it is
};
$("delay").oninput = drawDelay;
$("delay").onchange = (e) => setting("edge_delay_ms", Number(e.target.value));
$("change-role").onclick = () => {
  const online = desk?.online ? desk.devices.filter((d) => d.online) : [];
  if (online.length === 1) return run("set_main", { id: online[0].id }); // they stay connected
  const role = state.role === "host" ? "guest" : "host";
  const title = role === "host" ? "Use this computer's mouse and keyboard?" : "Control this computer from another one?";
  confirmAction(title, "The computers connected now will disconnect. They are remembered for when you change back.",
    role === "host" ? "Use this one" : "Control this one", () => { page = "desk"; run("set_role", { role }); });
};
$("quit").onclick = async () => {
  await fetch("quit", { method: "POST" }).catch(() => {});
  toast("Rybbon has stopped. You can close this window.");
};

/* Everything else */

for (const button of document.querySelectorAll("[data-role]")) {
  button.onclick = () => run("set_role", { role: button.dataset.role });
}
for (const button of document.querySelectorAll("[data-page]")) {
  button.onclick = () => { adding = false; tab = "general"; show(button.dataset.page); };
}
$("another").onclick = () => { adding = true; show("desk"); };
$("stop-adding").onclick = () => { adding = false; show("desk"); };
$("stop-pairing").onclick = () => run("cancel_pairing");
$("pairing").oncancel = () => run("cancel_pairing");
$("confirm-no").onclick = () => closeDialog($("confirm"));
$("fix-problem").onclick = () => run("fix_problem");
$("clear-transfers").onclick = () => run("clear_transfers");
$("clear-copied").onclick = () => run("clear_copied");
$("picker").onchange = (e) => sendFiles(pickFor, [...e.target.files]);
$("folder-picker").onchange = (e) => {
  const files = [...e.target.files].filter((f) => f.name !== ".DS_Store");
  if (files.length > MAX_FILES) return toast("That folder has too many files. Compress it first.");
  const inside = (f) => f.webkitRelativePath.split("/");
  if (files.length) sendFiles(pickFor, [{ name: inside(files[0])[0], files: files.map((f) => [inside(f).slice(1).join("/"), f]) }]);
};
// A file dropped anywhere else must not replace the window with its contents.
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => e.preventDefault());
addEventListener("resize", () => state && render());
new ResizeObserver(() => state?.role && desk && !$("page-desk").hidden && !dragging && drawDesk()).observe($("desk"));
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => state && render());

refresh();
keepRefreshing();
document.addEventListener("visibilitychange", refresh);
