"use strict";

/* The window in which people make their own orb: a live one beside everything that can be changed about it.
   What is made is one line of text (see looks.py), which every computer on the desk can draw. */

const make = {}; // its parts, once it was opened, and what is being made: {id, name, orb: see parseOwn, at: what the colour is for}
const LEAST = 2; // colours in a gradient

const hexOf = (rgb) => "#" + rgb.map((v) => Math.round(v * 255).toString(16).padStart(2, "0")).join("");
function hexToHsv(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255), high = Math.max(r, g, b), far = high - Math.min(r, g, b);
  const hue = !far ? 0 : high === r ? ((g - b) / far + 6) % 6 : high === g ? (b - r) / far + 2 : (r - g) / far + 4;
  return { h: hue * 60, s: high ? far / high : 0, v: high };
}
function hsvToHex({ h, s, v }) {
  return hexOf([5, 3, 1].map((n) => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); }));
}

/** Follow the mouse or finger from where it goes down on node: moved gets how far right and down it is, from 0 to 1. */
function follow(node, moved) {
  node.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    node.setPointerCapture(e.pointerId);
    const { left, top, width, height } = (node.dataset.along ? node.parentNode : node).getBoundingClientRect();
    const tell = (at) => moved(between((at.clientX - left) / width, 0, 1), between((at.clientY - top) / height, 0, 1));
    if (!node.dataset.along) tell(e);
    node.onpointermove = tell;
    node.onpointerup = node.onpointercancel = () => { node.onpointermove = null; };
  });
}

/** A bar with its name and number. */
function makeBar(key, name, max, unit, changed) {
  const number = el("span", { className: "soft" });
  const bar = el("input", { type: "range", id: "make-" + key, min: 0, max, step: 1, oninput: () => { changed(Number(bar.value)); drawMaker(); } });
  const line = el("label", { className: "bar" }, el("span", { textContent: name }), bar, number);
  return { line, name: line.firstChild, show: (value) => { bar.value = value; number.textContent = Math.round(value) + unit; fill(bar); } };
}

const target = () => (typeof make.at === "string" ? make.orb[make.at] : make.at); // a colour of the gradient, the light or the shade

function buildMaker() {
  const shape = (key) => (value) => { make.orb[key] = value; };
  make.ball = new Orb(11);
  make.ball.node.onpointerdown = (e) => make.ball.press(e);
  make.nameField = el("input", { id: "make-name", maxLength: 40, ariaLabel: "Name", onkeydown: (e) => { if (e.key === "Enter") saveOrb(); } });
  make.kinds = [0, 1].map((round) => el("button", { id: round ? "make-round" : "make-linear", className: "plain", textContent: round ? "Round" : "Linear",
    onclick: () => { make.orb.round = round; drawMaker(); } }));
  make.track = el("div", { className: "ramp" });
  make.track.append(el("i"));
  make.track.firstChild.onclick = (e) => { const { left, width } = make.track.getBoundingClientRect(); addStop(((e.clientX - left) / width) * 100); };
  make.add = el("button", { id: "make-add", className: "white", onclick: () => addStop() }, icon("plus"), "Add colour");
  make.less = el("button", { id: "make-less", className: "plain", textContent: "Remove colour", onclick: () => removeStop() });
  make.lights = ["light", "shade"].map((what) => el("button", { id: "make-" + what, className: "tint", onclick: () => pickTarget(what) },
    el("i", { className: "swatch" }), what === "light" ? "Highlight" : "Shadow"));

  // The colour itself: the field for how strong and bright it is, and the bar for which one.
  make.dot = el("i");
  make.field = el("div", { className: "field", tabIndex: 0, role: "slider", id: "make-field", ariaLabel: "Saturation and brightness" }, make.dot);
  follow(make.field, (x, y) => paintTarget({ s: x, v: 1 - y }));
  make.field.onkeydown = (e) => {
    const [right, up] = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key] || [];
    if (right === undefined) return;
    e.preventDefault();
    paintTarget({ s: between(make.hsv.s + right / 50, 0, 1), v: between(make.hsv.v + up / 50, 0, 1) });
  };
  make.hue = el("input", { type: "range", id: "make-hue", className: "hue", min: 0, max: 359, step: 1, ariaLabel: "Hue", oninput: (e) => paintTarget({ h: Number(e.target.value) }) });
  make.hex = el("input", { id: "make-hex", maxLength: 7, spellcheck: false, ariaLabel: "Colour code", onchange: () => {
    const code = make.hex.value.trim().replace(/^#/, "").toLowerCase(), whole = code.length === 3 ? [...code].map((c) => c + c).join("") : code;
    if (/^[0-9a-f]{6}$/.test(whole)) { target().colour = "#" + whole; make.hsv = hexToHsv(target().colour); }
    drawMaker();
  } });
  make.solid = makeBar("solid", "Opacity", 100, "%", (value) => { target()[typeof make.at === "string" ? "strong" : "solid"] = value; });
  make.place = makeBar("place", "Position", 100, "%", (value) => { make.at.at = value; });
  make.bars = { angle: makeBar("angle", "Angle", 359, "°", shape("angle")), blend: makeBar("blend", "Blend", 100, "%", shape("blend")),
    swirl: makeBar("swirl", "Swirl", 200, "%", shape("swirl")), speed: makeBar("speed", "Speed", 300, "%", shape("speed")), grain: makeBar("grain", "Grain", 300, "%", shape("grain")) };

  make.problem = el("p", { className: "error", role: "alert" });
  make.remove = el("button", { id: "make-remove", className: "plain danger", textContent: "Delete orb", onclick: () => confirmAction(`Delete ${make.name}?`,
    "Computers and scenes that use it get another one.", "Delete orb", () => { closeDialog($("maker")); run("remove_orb", { id: make.id }); }) });
  make.save = el("button", { id: "make-save", className: "dark", textContent: "Save orb", onclick: saveOrb });
  $("maker").append(
    el("div", { className: "making" }, make.ball.node, make.nameField,
      el("button", { id: "make-surprise", className: "white", onclick: surprise }, "Surprise me")),
    el("div", { className: "parts" },
      el("section", {}, el("div", { className: "row" }, el("h3", { textContent: "Gradient" }), el("div", { className: "kinds" }, ...make.kinds)),
        make.track, el("div", { className: "row" }, make.add, make.less)),
      el("section", {}, el("div", { className: "row" }, make.title = el("h3"), el("div", { className: "tints" }, ...make.lights)),
        el("div", { className: "colour" }, make.field, el("div", {}, make.hue, el("label", { className: "bar" }, el("span", { textContent: "Code" }), make.hex), make.solid.line, make.place.line))),
      el("section", { className: "shape" }, el("h3", { textContent: "Shape and movement" }), ...Object.values(make.bars).map((bar) => bar.line))),
    el("div", { className: "row end" }, make.remove, make.problem, el("button", { id: "make-cancel", className: "white", textContent: "Cancel", onclick: () => closeDialog($("maker")) }), make.save));
}

/** Open it with that look to begin with. orb is the one of the list to change, or null for a new one, which wear then gets. */
function openMaker(look, orb, wear) {
  if (!make.ball) buildMaker();
  const names = new Set((desk?.orbs || []).map((o) => o.name));
  Object.assign(make, { id: orb?.id || "o" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8), orb: openOrb(look), old: orb?.look, wear });
  make.name = orb?.name || ["My orb", ...Array.from({ length: 30 }, (_, i) => `My orb ${i + 2}`)].find((name) => !names.has(name));
  make.nameField.value = make.name;
  make.remove.hidden = !orb;
  make.problem.textContent = "";
  pickTarget(make.orb.stops[1] || make.orb.stops[0]);
  openDialog($("maker"));
}

/** Choose what the colour is for. */
function pickTarget(what) {
  make.at = what;
  make.hsv = hexToHsv(target().colour);
  drawMaker();
}

function paintTarget(changes) {
  Object.assign(make.hsv, changes); // kept beside the code, as black and grey would forget their hue
  target().colour = hsvToHex(make.hsv);
  drawMaker();
}

/** A new colour there, or in the widest gap. It is what the gradient has there, so nothing jumps. */
function addStop(at) {
  const stops = [...make.orb.stops].sort((a, b) => a.at - b.at);
  if (stops.length >= STEPS) return;
  if (at === undefined) {
    const gaps = stops.slice(1).map((s, i) => [s.at - stops[i].at, (s.at + stops[i].at) / 2]);
    at = gaps.sort((a, b) => b[0] - a[0])[0][1];
  }
  const after = stops.findIndex((s) => s.at >= at), one = stops[after < 0 ? stops.length - 1 : Math.max(0, after - 1)], two = stops[after < 0 ? stops.length - 1 : after];
  const far = two.at === one.at ? 0 : between((at - one.at) / (two.at - one.at), 0, 1), part = (hex, i) => parseInt(hex.slice(i, i + 2), 16) / 255;
  const fresh = { colour: hexOf([1, 3, 5].map((i) => part(one.colour, i) * (1 - far) + part(two.colour, i) * far)), solid: Math.round(one.solid * (1 - far) + two.solid * far), at: Math.round(at) };
  make.orb.stops.push(fresh);
  pickTarget(fresh);
}

function removeStop(stop = make.at) {
  const { stops } = make.orb;
  if (stops.length <= LEAST || !stops.includes(stop)) return;
  make.orb.stops = stops.filter((s) => s !== stop);
  pickTarget(make.orb.stops.reduce((a, b) => (Math.abs(b.at - stop.at) < Math.abs(a.at - stop.at) ? b : a)));
}

/** Colours that go together: neighbours on the circle, now and then with one from across it, from light to deep. */
function surprise() {
  const hue = Math.random() * 360, way = Math.random() < .5 ? -1 : 1, step = 18 + Math.random() * 34, count = 3 + Math.floor(Math.random() * 3), across = Math.random() < .35;
  const colour = (h, s, v) => hsvToHex({ h: ((h % 360) + 360) % 360, s, v });
  Object.assign(make.orb, { ...PLAIN, angle: Math.floor(Math.random() * 360), round: Number(Math.random() < .25), swirl: 60 + Math.round(Math.random() * 80) });
  make.orb.stops = Array.from({ length: count }, (_, i) => {
    const far = i / (count - 1);
    return { colour: colour(hue + way * step * i + (across && i === count - 1 ? 150 : 0), .28 + .55 * Math.sin(Math.PI * (.2 + .6 * far)), .97 - .3 * far), solid: 100, at: Math.round(far * 100) };
  });
  make.orb.light = { colour: colour(hue - way * 12, .14, 1), strong: 95 };
  make.orb.shade = { colour: colour(hue + way * step * count, .8, .36), strong: 90 };
  pickTarget(make.orb.stops[1]);
  make.ball.press();
}

function drawMaker() {
  const { orb } = make, { stops } = orb, chosen = target(), gradient = typeof make.at !== "string";
  make.ball.wear(writeOwn(orb), null, true);
  make.ball.draw();
  make.kinds.forEach((button, i) => button.setAttribute("aria-pressed", i === orb.round));
  const sorted = [...stops].sort((a, b) => a.at - b.at), clear = (s) => s.colour + Math.round(s.solid * 2.55).toString(16).padStart(2, "0");
  make.track.firstChild.style.backgroundImage = `linear-gradient(90deg, ${sorted.map((s) => `${clear(s)} calc(11px + (100% - 22px) * ${s.at / 100})`)})`;
  const handles = [...make.track.querySelectorAll("button")];
  stops.forEach((stop, i) => {
    const handle = handles[i] || make.track.appendChild(makeHandle());
    handle.stop = stop;
    handle.style.left = stop.at + "%";
    handle.style.backgroundColor = stop.colour;
    handle.setAttribute("aria-pressed", stop === chosen);
    handle.ariaLabel = `Colour at ${Math.round(stop.at)}%`;
  });
  handles.slice(stops.length).forEach((handle) => handle.remove());
  make.add.disabled = stops.length >= STEPS;
  make.less.disabled = !gradient || stops.length <= LEAST;
  make.lights.forEach((button, i) => {
    const what = ["light", "shade"][i];
    button.setAttribute("aria-pressed", make.at === what);
    button.firstChild.style.background = orb[what].colour;
  });
  make.title.textContent = gradient ? `Colour ${sorted.indexOf(chosen) + 1} of ${stops.length}` : make.at === "light" ? "Highlight" : "Shadow";
  make.field.style.backgroundColor = `hsl(${make.hsv.h} 100% 50%)`;
  Object.assign(make.dot.style, { left: make.hsv.s * 100 + "%", top: (1 - make.hsv.v) * 100 + "%", backgroundColor: chosen.colour });
  make.field.setAttribute("aria-valuetext", `${Math.round(make.hsv.s * 100)}% saturation, ${Math.round(make.hsv.v * 100)}% brightness`);
  make.hue.value = make.hsv.h;
  if (document.activeElement !== make.hex || make.hex.value.length === 7) make.hex.value = chosen.colour;
  make.solid.name.textContent = gradient ? "Opacity" : "Strength";
  make.solid.show(gradient ? chosen.solid : chosen.strong);
  make.place.line.classList.toggle("off", !gradient);
  make.place.line.querySelector("input").disabled = !gradient;
  make.place.show(gradient ? chosen.at : 0);
  for (const [key, bar] of Object.entries(make.bars)) bar.show(orb[key]);
  make.bars.angle.line.querySelector("input").disabled = Boolean(orb.round);
}

/** One colour of the gradient, on the bar. It is dragged along it, or moved with the arrow keys. */
function makeHandle() {
  const handle = el("button", { type: "button" });
  handle.dataset.along = "1";
  handle.addEventListener("pointerdown", () => pickTarget(handle.stop));
  handle.onclick = () => { if (make.at !== handle.stop) pickTarget(handle.stop); };
  follow(handle, (x) => { handle.stop.at = Math.round(x * 100); drawMaker(); });
  handle.onkeydown = (e) => {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
    if (step) { e.preventDefault(); handle.stop.at = between(handle.stop.at + step, 0, 100); pickTarget(handle.stop); }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); removeStop(handle.stop); }
  };
  return handle;
}

async function saveOrb() {
  const { id, old, wear } = make, look = writeOwn(make.orb);
  make.save.disabled = true;
  try {
    await send("save_orb", { id, name: make.nameField.value, look });
    closeDialog($("maker"));
    if (!old) await wear(look); // what wore the old one has changed along with it
    await refresh();
  } catch (e) {
    make.problem.textContent = e.message;
  }
  make.save.disabled = false;
}
