"use strict";
/* The front page. Its computers and graphs are drawn by the app's own code, in demo/. */

function svg(tag, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const within = (v, least, most) => Math.min(most, Math.max(least, v));

/* The light where the cursor crosses. It has the shape, colours and timing of sidestep/light.py. */

const COLOURS = { mac: ["#ffc79f", "#f07a48", "#c98a86", "#5d8fb8"], pc: ["#c4e8ff", "#3fb0cf", "#1f8f9c", "#7fa9d8"] };
const DEPTH = 190, SECONDS = 1.4, CURVE = [.25, .1, .25, 1];
const shining = (t) => (t < .12 ? t / .12 * (2 - t / .12) : t < .4 ? 1 : (1 - (t - .4) / .6) ** 1.5);
const ease = (t) => {
  const at = (a, b, u) => 3 * (1 - u) ** 2 * u * a + 3 * (1 - u) * u * u * b + u ** 3;
  let low = 0, high = 1;
  for (let i = 0; i < 18; i++) { const m = (low + high) / 2; if (at(CURVE[0], CURVE[2], m) < t) low = m; else high = m; }
  return at(CURVE[1], CURVE[3], low);
};

function strip(colours, tail, head, depth, scale) {
  const c = document.createElement("canvas");
  c.width = Math.ceil(tail + head); c.height = Math.ceil(depth);
  const g = c.getContext("2d"), middle = tail / (tail + head), line = g.createLinearGradient(0, 0, c.width, 0);
  [...colours].reverse().forEach((colour, i) => line.addColorStop((i + .5) / 4, colour));
  g.fillStyle = line; g.fillRect(0, 0, c.width, c.height);
  g.globalCompositeOperation = "destination-in";
  const along = g.createLinearGradient(0, 0, c.width, 0), inward = g.createLinearGradient(0, 0, 0, c.height);
  for (let i = 0; i <= 60; i++) { const x = i / 60, n = (x - middle) / (1 - middle); along.addColorStop(x, `rgb(0 0 0 / ${x < middle ? (x / middle) ** 1.7 : (1 - n) ** 2 * (1 + 2 * n)})`); }
  for (let i = 0; i <= 60; i++) { const y = (i / 60) ** 2, z = y * depth / scale; inward.addColorStop(y, `rgb(0 0 0 / ${Math.min(1, .5 * Math.exp(-z / 5) + .72 * Math.exp(-z / 48)) * (1 - y) ** .8})`); }
  g.fillStyle = along; g.fillRect(0, 0, c.width, c.height);
  g.fillStyle = inward; g.fillRect(0, 0, c.width, c.height);
  return c;
}


/** Two ways along one side of a screen, from where the cursor crosses to both corners. */
class Light {
  shining = [];

  constructor(canvas) { this.canvas = canvas; }

  shine(edge, at, look, arriving) {
    const canvas = this.canvas, w = canvas.width = canvas.offsetWidth * 2, h = canvas.height = canvas.offsetHeight * 2;
    const length = edge === "left" || edge === "right" ? h : w;
    // These screens are small, so the light reaches a little deeper than to scale.
    const scale = w / 1500, tail = length * (arriving ? 1.3 : .8), head = length * .12 + 40 * scale, from = within(at, .01, .99) * length;
    this.shining = this.shining.slice(-2);
    this.shining.push({ start: performance.now(), far: arriving ? Math.max(from, length - from) : length * .34, tail, edge,
      image: strip(COLOURS[look], tail, head, DEPTH * scale, scale), ways: [[from, length], [from, 0]] });
    if (this.shining.length === 1) requestAnimationFrame((time) => this.frame(time));
  }

  frame(time) {
    const { width: w, height: h } = this.canvas, g = this.canvas.getContext("2d");
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, w, h);
    this.shining = this.shining.filter((l) => time - l.start < SECONDS * 1000);
    for (const l of this.shining) {
      const t = Math.max(0, (time - l.start) / 1000 / SECONDS), gone = l.far * ease(t);
      g.globalAlpha = shining(t);
      for (const [first, last] of l.ways) {
        // Lay the side along the top, with the light going right.
        const way = last > first ? 1 : -1;
        g.save();
        g.setTransform(...{ left: [0, way, 1, 0, 0, first], right: [0, way, -1, 0, w, first], top: [way, 0, 0, 1, first, 0], bottom: [way, 0, 0, -1, first, h] }[l.edge]);
        g.beginPath(); g.rect(0, 0, Math.abs(last - first), l.image.height); g.clip();
        g.drawImage(l.image, gone - l.tail, 0);
        g.restore();
      }
    }
    if (this.shining.length) requestAnimationFrame((next) => this.frame(next));
  }
}

/* The computers. Dragging one turns it, dragging its name moves it, and the cursor crosses wherever they meet. */

const stage = $("stage"), OTHER = { pc: "mac", mac: "pc" }, OPPOSITE = { left: "right", right: "left", top: "bottom", bottom: "top" };
const narrow = matchMedia("(max-width: 1020px)"); // a phone or tablet, which has a page of its own
const START = narrow.matches ? { pc: { x: .36, y: .37, yaw: .34 }, mac: { x: .66, y: .63, yaw: -.46 } }
  : { pc: { x: .365, y: .42, yaw: .3 }, mac: { x: .64, y: .46, yaw: -.42 } };
const computers = {};
let on = null, own = false, round = 0, front = 1;

class Computer {
  constructor(id) {
    this.id = id;
    this.node = $(id);
    this.body = this.node.querySelector(".body");
    this.face = this.node.querySelector(".face");
    this.name = this.node.querySelector(".name");
    this.arrow = this.node.querySelector(".arrow");
    this.light = new Light(this.face.querySelector("canvas"));
    this.device = new Device(this.body, this.face);
    this.device.set({ laptop: id === "mac", yaw: START[id].yaw, faint: false });
    if (!still.matches) this.device.now.yaw += id === "mac" ? 1.5 : -1.5; // they turn to face you as the page opens
    this.home();
    this.wire();
  }

  home() {
    this.device.rest = { yaw: START[this.id].yaw, pitch: this.device.kind.pitch };
    this.device.goal = null;
    this.device.move();
    this.to(START[this.id]);
  }

  to({ x, y }) {
    [this.x, this.y] = [within(x, .1, .9), within(y, .25, .75)];
    Object.assign(this.node.style, { left: this.x * 100 + "%", top: this.y * 100 + "%" });
  }

  turn(yaw, pitch = 0) {
    const { rest } = this.device;
    this.device.goal = null;
    this.device.rest = { yaw: rest.yaw + yaw, pitch: within(rest.pitch + pitch, .02, 1) };
    this.device.move();
    $("back").hidden = false;
  }

  wire() {
    const drag = (handle, moved, dropped) => {
      handle.onpointerdown = (start) => {
        if (start.button) return;
        handle.setPointerCapture(start.pointerId);
        this.node.style.zIndex = ++front;
        this.node.classList.add("held");
        let last = start, speed = [0, 0];
        handle.onpointermove = (e) => {
          speed = [e.clientX - last.clientX, e.clientY - last.clientY];
          last = e;
          moved(...speed);
        };
        handle.onpointerup = handle.onpointercancel = () => {
          handle.onpointermove = handle.onpointerup = handle.onpointercancel = null;
          this.node.classList.remove("held");
          dropped(...speed);
        };
      };
    };
    const { width } = this.body.getBoundingClientRect(), by = Math.PI * 1.3 / Math.max(200, width);
    drag(this.body, (dx, dy) => this.turn(dx * by, dy * .005), (dx) => this.turn(within(dx, -30, 30) * by * 3));
    drag(this.name, (dx, dy) => {
      const { width: w, height: h } = stage.getBoundingClientRect(), swing = (now, v) => within(now + v * .012, -.7, .7);
      this.to({ x: this.x + dx / w, y: this.y + dy / h });
      if (!still.matches) {
        const { push } = this.device;
        this.device.push = { yaw: swing(push.yaw, dx), pitch: swing(push.pitch, dy) * .7 };
        this.device.move();
      }
      $("back").hidden = false;
    }, () => demonstrate(1));

    this.body.onkeydown = (e) => {
      const step = { ArrowLeft: [-.3, 0], ArrowRight: [.3, 0], ArrowUp: [0, .1], ArrowDown: [0, -.1] }[e.key];
      if (step) { e.preventDefault(); this.turn(...step); }
    };
    this.name.onkeydown = (e) => {
      const step = { ArrowLeft: [-.05, 0], ArrowRight: [.05, 0], ArrowUp: [0, -.06], ArrowDown: [0, .06] }[e.key];
      if (!step) return;
      e.preventDefault();
      this.to({ x: this.x + step[0], y: this.y + step[1] });
      $("back").hidden = false;
    };

    // It leans towards the mouse a little, and the mouse on its display is the cursor.
    this.body.addEventListener("pointermove", (e) => {
      if (still.matches || e.buttons || e.pointerType === "touch") return;
      const r = this.body.getBoundingClientRect(), { rest } = this.device, way = (at, from, size) => within(((at - from) / size) * 2 - 1, -1, 1);
      this.device.goal = { yaw: rest.yaw + way(e.clientX, r.x, r.width) * .16, pitch: rest.pitch + way(e.clientY, r.y, r.height) * .08 };
      this.device.move();
    });
    this.body.addEventListener("pointerleave", () => { this.device.goal = null; this.device.move(); });
    const take = (e) => {
      if (e.buttons && e.type === "pointerenter") return;
      own = true;
      const r = this.face.getBoundingClientRect();
      arrive(this.id, [(e.clientX - r.x) / r.width, (e.clientY - r.y) / r.height]);
    };
    this.face.addEventListener("pointerenter", (e) => e.pointerType !== "touch" && take(e));
    this.face.addEventListener("click", take);
  }
}

/** The side of the first computer where the second one stands. */
function side(from, to) {
  const { width, height } = stage.getBoundingClientRect(), [dx, dy] = [(to.x - from.x) * width, (to.y - from.y) * height];
  return Math.abs(dx) * .6 >= Math.abs(dy) ? (dx > 0 ? "right" : "left") : dy > 0 ? "bottom" : "top";
}

function arrive(id, at = [.5, .5]) {
  if (on === id) return;
  const was = on;
  on = id;
  for (const c of Object.values(computers)) {
    const here = c.id === id;
    c.node.classList.toggle("on", here);
    c.name.querySelector("span").textContent = here ? "The cursor is here" : "Connected";
  }
  reveal([computers[id].name.querySelector("span")], 10);
  if (!was || still.matches) return;
  const edge = side(computers[was], computers[id]), along = at[edge === "left" || edge === "right" ? 1 : 0];
  computers[was].light.shine(edge, along, id, false);
  computers[id].light.shine(OPPOSITE[edge], along, id, true);
}

/** Move the drawn cursor over a display. Places are from 0 to 1 each way. */
async function glide(id, from, to, easing) {
  const { arrow, face } = computers[id], at = ([x, y]) => `${face.offsetWidth * x}px ${face.offsetHeight * y}px`;
  arrow.style.opacity = 1;
  await arrow.animate([{ translate: at(from) }, { translate: at(to) }], { duration: 850, easing, fill: "forwards" }).finished.catch(() => {});
}

/** The cursor crosses by itself a few times, until the visitor's own mouse takes over. */
async function demonstrate(times = 3) {
  const mine = ++round, gone = () => own || mine !== round;
  own = false;
  if (!on) arrive("pc");
  const hide = () => Object.values(computers).forEach((c) => { c.arrow.style.opacity = 0; });
  hide();
  if (still.matches) return;
  for (let i = 0; i < times * 2 - 1 && !gone(); i++) {
    await wait(i ? 1900 : times > 1 ? 1500 : 350);
    if (gone()) break;
    const from = on, to = OTHER[from], edge = side(computers[from], computers[to]);
    const spot = (which, deep) => ({ left: [-deep, .6], right: [1 + deep, .6], top: [.5, -deep], bottom: [.5, 1 + deep] }[which]);
    await glide(from, [.62, .7], spot(edge, .06), "cubic-bezier(.5, 0, .9, .7)");
    if (gone()) break;
    hide();
    arrive(to, [.5, .6]);
    await glide(to, spot(OPPOSITE[edge], .06), [.62, .7], "cubic-bezier(.1, .4, .3, 1)");
  }
  if (own && mine === round) hide();
}

if (openable()) {
  stage.classList.remove("flat");
  for (const id of ["pc", "mac"]) computers[id] = new Computer(id);
  $("back").onclick = () => {
    for (const c of Object.values(computers)) c.home();
    $("back").hidden = true;
    demonstrate(1);
  };
  demonstrate();
}

/* There is no mouse to lean towards on a phone, so scrolling turns them. */
addEventListener("scroll", () => {
  if (!narrow.matches || still.matches || scrollY > innerHeight * 1.2) return;
  const gone = within(scrollY / innerHeight, 0, 1);
  for (const { device, id } of Object.values(computers)) {
    device.goal = gone < .01 ? null : { yaw: device.rest.yaw + (id === "pc" ? 1.5 : -1.5) * gone, pitch: device.rest.pitch }; // not tipped, which would move their lower edge
    device.move();
  }
}, { passive: true });

addEventListener("look", () => Object.values(computers).forEach((c) => c.device.draw()));

/** Whether this browser can draw them; without it, there are the two displays alone. */
function openable() {
  if (studio === undefined) studio = openStudio();
  return Boolean(studio);
}

/* What comes into view arrives as in the app: one by one, from the right */

const arriving = [...document.querySelectorAll(".phone article > :not(.show), .rest > *, .more h2, .capsules, .private h2, .private > p, .tag, .get > *")];
if (!still.matches) {
  for (const node of arriving) node.classList.add("later");
  const watch = new IntersectionObserver((seen) => {
    const now = seen.filter((s) => s.isIntersecting).map((s) => s.target);
    for (const node of now) { node.classList.remove("later"); watch.unobserve(node); }
    reveal(now, 40);
  }, { rootMargin: innerWidth > 1020 ? "0px 0px -6% 0px" : "0px 0px -14% 0px" }); // on a phone only what can be watched arriving
  for (const node of arriving) watch.observe(node);
}

/* The app itself, in a frame. It is fetched shortly before it is needed, and rests while out of sight. */

/** What answers in a frame, once all of it is there. */
const inFrame = (frame) => (frame.contentDocument?.readyState === "complete" ? frame.contentWindow.demo : undefined);

function frame(node, wide, ready = () => {}) {
  const inside = node.querySelector("iframe");
  let near = false; // whether any of it can be seen
  const fit = () => {
    if (!wide) return;
    const across = wide(node.clientWidth), scale = node.clientWidth / across;
    Object.assign(inside.style, { width: across + "px", height: node.clientHeight / scale + "px", scale: String(scale) });
  };
  addEventListener("look", () => inFrame(inside)?.look(document.documentElement.dataset.theme));
  const seen = () => inFrame(inside)?.seen(near);
  new ResizeObserver(fit).observe(node);
  inside.onload = () => { seen(); if (inFrame(inside)) ready(); };
  new IntersectionObserver((all) => {
    if (all.at(-1).isIntersecting && inside.offsetWidth && !inside.src) inside.src = inside.dataset.src;
  }, { rootMargin: "60% 0px" }).observe(node);
  new IntersectionObserver((all) => { near = all.at(-1).isIntersecting; seen(); }).observe(node);
  return inside;
}

/* Scrolling goes through the pages of the app */

const tour = document.querySelector(".tour"), chapters = [...document.querySelectorAll("#chapters li")], tabs = [...document.querySelectorAll("#chapters h3 button")];
let chapter = 0;
const app = frame($("app"), () => 1280, () => inFrame(app).go(tabs[chapter].dataset.page));
const pin = document.querySelector(".tour-pin");
const step = () => (tour.offsetHeight - pin.offsetHeight) / chapters.length;

function follow() {
  if (!tour.offsetHeight) return;
  const now = within(Math.floor((scrollY - tour.offsetTop) / step()), 0, chapters.length - 1);
  if (now === chapter) return;
  chapter = now;
  quiet();
  chapters.forEach((li, i) => {
    li.classList.toggle("now", i === now);
    tabs[i].setAttribute("aria-expanded", i === now);
  });
  reveal([chapters[now].querySelector("p")], 24, 120);
  inFrame(app)?.go(tabs[now].dataset.page);
}
/* The balls of colour on the Sound page answer to a press, and to the visitor's voice if they want that. It stays in this page. */

const talk = $("talk"), [talkName, talkNote] = talk.querySelectorAll("b, span"), promise = talkNote.textContent;
let ears = null; // the microphone while it is on, and what listens to it

function quiet(note = promise) {
  ears?.stream?.getTracks().forEach((track) => track.stop());
  ears?.context.close();
  ears = null;
  inFrame(app)?.listen(null);
  talk.classList.remove("on");
  talkName.textContent = "Talk to the orbs";
  talkNote.textContent = note;
}

talk.onclick = async () => {
  if (ears) return quiet();
  const mine = ears = { context: new AudioContext() }; // Safari starts it only within the press
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (ears !== mine) return stream.getTracks().forEach((track) => track.stop()); // scrolled on before the answer
    mine.stream = stream;
    stream.getTracks()[0].onended = () => ears === mine && quiet();
    const ear = new AnalyserNode(mine.context, { fftSize: 2048 });
    mine.source = mine.context.createMediaStreamSource(stream);
    mine.source.connect(ear);
    await mine.context.resume();
    if (ears !== mine) return;
    inFrame(app)?.listen(ear);
    talk.classList.add("on");
    talkName.textContent = "Stop listening";
    talkNote.textContent = "Speak, sing or clap";
  } catch (e) {
    if (ears === mine) quiet(e.name === "NotFoundError" ? "No microphone was found" : "Your browser did not allow it");
  }
};
document.addEventListener("visibilitychange", () => document.hidden && ears && quiet());

talk.hidden = !navigator.mediaDevices?.getUserMedia;
narrow.addEventListener("change", () => ears && quiet());

addEventListener("scroll", follow, { passive: true });
follow();

tabs.forEach((tab, i) => {
  tab.onclick = () => scrollTo({ top: tour.offsetTop + step() * (i + .3), behavior: still.matches ? "auto" : "smooth" });
});

/* Balls of colour as in the app. They are fetched only where they are shown. */

/** What orbs.js needs from the app's own code. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/** Call seen with whether any of it is on the screen, whenever that changes. In a busy moment several changes come at once. */
const whenSeen = (node, seen, threshold = 0) => new IntersectionObserver((all) => seen(all.at(-1).isIntersecting), { threshold }).observe(node);

/** One that drifts by itself, and that a finger or the mouse pushes about. */
function ball(seed, look, place, sound, behind) {
  const orb = new Orb(seed, behind);
  orb.wear(look, sound);
  orb.node.onpointerdown = (e) => orb.press(e);
  // Once when the mouse moves onto it, but not when it only rolls by under one that stands still.
  let over = false;
  orb.node.onpointermove = (e) => { if (e.pointerType === "mouse" && !over) { over = true; orb.press(e); } };
  orb.node.onpointerleave = () => { over = false; };
  whenSeen(place || orb.node, (seen) => {
    orb.node.classList.toggle("unseen", !seen); // nothing is drawn out of sight
    if (seen) Orb.go();
  });
  return orb;
}

// The three scenes that Rybbon starts with, and what someone may have added, up to the twelve there is room for. Each has its own colours.
const SCENES = [
  ["Call", "ember", 52], ["Work", "green", 67], ["Movie night", "pink", 41], ["Gaming", "lagoon", 23],
  ["Focus", "amber", 14], ["Music", "violet", 35], ["Reading", "meadow", 72], ["Podcast", "garnet", 29],
  ["Study", "teal", 11], ["Party", "citrus", 58], ["Late night", "graphite", 46], ["Streaming", "aurora", 83],
];
const scene = ([name, look, seed], place) => el("div", {}, ball(seed, look, place).node, el("b", { textContent: name }));

/** The page for a phone. */
function colourPhone() {
  // What is played on the one is heard on the other.
  const both = [ball(11, colours[0]), ball(18.3, colours[1])];
  $("hear").append(...both.map((orb) => orb.node));
  both.forEach((orb, i) => orb.node.addEventListener("pointerdown", () => setTimeout(() => {
    const { left, top, width, height } = both[1 - i].node.getBoundingClientRect();
    both[1 - i].press({ clientX: left + width * (i ? .8 : .2), clientY: top + height / 2 });
  }, 260)));

  $("scenes").append(...SCENES.slice(0, 3).map((one) => scene(one, $("scenes"))));
  roll($("scenes"), 1.28, .22, .09, 1);
}

/** Sound for them to move to, though nobody hears it: these notes over and over, while they are on the screen. Each says how long
    it is until the next one, how strong it is and how high, from 0 for a deep drum to 1 for a hiss. */
function tune(node, level, notes) {
  const sound = { hits: [], level };
  let timer, next = 0;
  const play = () => {
    const [wait, force, high] = notes[next++ % notes.length];
    sound.hits = [...sound.hits.slice(-5), { at: performance.now(), force, high }];
    timer = setTimeout(play, wait * 1000);
  };
  whenSeen(node, (seen) => { clearTimeout(timer); if (seen && !still.matches) play(); });
  return sound;
}
const BEAT = [[.6, .95, .05], [.3, .55, .5], [.3, .3, .95], [.6, .8, .1], [.6, .6, .6]];
const TALK = [[.24, .5, .3], [.2, .35, .6], [.34, .6, .25], [.22, .4, .45], [1.1, .55, .3], [.26, .45, .5], [.3, .6, .3], [1.4, .4, .4]];

/** The colours of the orbs for sound, new with every visit: one of each row, so that no two look alike, in any order. */
const any = (list) => list.splice(Math.floor(Math.random() * list.length), 1)[0];
const rows = [["teal", "lagoon"], ["sunset", "ember", "amber", "citrus"], ["green", "meadow", "aurora"], ["violet", "pink", "garnet", "graphite"]];
const colours = Array.from({ length: 4 }, () => any(any(rows)));

/** Two computers and what goes from the first to the second. The button swaps them, as in the app. If it is sound, notes and level
    say how they move to it, the second a moment later. */
function route(texts, seed, [pc, mac], { notes, level, swapped } = {}) {
  const looks = { "Windows PC": pc, MacBook: mac }, node = el("div", { className: "ends" }), sound = notes && tune(node, level, notes);
  let names = Object.keys(looks), turns = 0;
  if (swapped) names.reverse();
  const ends = texts.map((text, i) => {
    const end = { orb: ball(seed + i * 7.3, looks[names[i]], node, sound, i * 220), name: el("b", { textContent: names[i] }) };
    node.append(el("div", {}, end.orb.node, el("span", { className: "soft", textContent: text }), end.name));
    return end;
  });
  const swap = el("button", { type: "button", ariaLabel: "Swap the two computers", title: "Swap" });
  swap.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 8.5h14M14.5 4.5l4 4-4 4M19.5 15.5h-14M9.5 11.5l-4 4 4 4"/></svg>';
  swap.onclick = () => {
    names.reverse();
    swap.firstChild.style.rotate = ++turns * 180 + "deg";
    ends.forEach(({ orb, name }, i) => { orb.wear(looks[names[i]], sound); name.textContent = names[i]; });
  };
  node.append(swap);
  return node;
}

const ICONS = {
  photo: '<rect x="4" y="5" width="16" height="14" rx="3.5"/><circle cx="9" cy="10" r="1.4"/><path d="M5 17l4.6-3.8 2.8 2.2 3.2-3.2 4 3.6"/>',
  page: '<path d="M7 3.5h6.5L18.5 8.5v9a3 3 0 0 1-3 3H7.5a3 3 0 0 1-3-3v-11a3 3 0 0 1 3-3zM13.5 3.8V8.5h4.7"/>',
  folder: '<path d="M3.5 8a2.5 2.5 0 0 1 2.5-2.5h3.2l2.3 2.5H18a2.5 2.5 0 0 1 2.5 2.5v6A2.5 2.5 0 0 1 18 19H6a2.5 2.5 0 0 1-2.5-2.5z"/>',
};
const FILES = [
  ["photo", "Beach.jpg", "violet", 35], ["page", "Trip plan.pdf", "teal", 11], ["folder", "Holiday", "ember", 52], ["photo", "Garden.jpg", "green", 67],
  ["page", "Budget.xlsx", "lagoon", 23], ["photo", "Party.jpg", "pink", 41], ["folder", "Music", "garnet", 29], ["page", "Recipe.pdf", "amber", 14],
  ["photo", "Lake.jpg", "aurora", 83], ["page", "Letter.docx", "graphite", 46], ["folder", "Work", "citrus", 58], ["photo", "Forest.jpg", "meadow", 72],
];
const AROUND = 2.36; // from the middle of the ring to that of a ball in it, in balls
const FLIGHT = 900; // milliseconds
const STEP = 1.22; // from one ball to the next, in the ring as well as beside it

/** Files as balls. They go into the ring one after the other, and the number in it counts them. When it is full it starts anew.
    A press sends one there, or back, and they can be dragged as well. The ring turns as the page is scrolled. */
function sorting(node) {
  const ring = node.querySelector(".ring"), number = ring.querySelector(".dots"), hollows = [...ring.querySelectorAll("i")], held = hollows.map(() => null);
  let timer, seen = false, size = 0, turn = 0; // how often the ring has gone round
  const files = FILES.map(([icon, name, look, seed], i) => {
    const orb = ball(seed, look, node), item = el("div", { className: "file", tabIndex: 0, role: "button" }, el("div", {}, orb.node));
    item.firstChild.insertAdjacentHTML("beforeend", `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[icon]}</svg>`);
    return { orb, item, name, i, place: [0, 0], from: null, since: 0 }; // where it is, and where it flies from since when
  });
  const at = (file) => held.indexOf(file); // which hollow it is in, or -1

  /** Show which hollow is the next to get one, or none. */
  const aim = (n) => hollows.forEach((hollow, i) => hollow.classList.toggle("next", i === n));

  /** Where a hollow is, in balls from the middle. The first starts at the top, and they go round with the clock. */
  const round = (n) => (n / 12 + turn) * 2 * Math.PI;
  const spot = (n) => [Math.sin(round(n)) * AROUND, -Math.cos(round(n)) * AROUND];
  /** Where a file waits: in two columns at the edge of the page, one half on the right and the other straight across from it. */
  function beside(i) {
    const right = node.offsetWidth / 2 / size - .5 - (i % 6 < 3 ? STEP : 0), down = (i % 3 - 1) * STEP;
    return i < 6 ? [right, down] : [-right, -down];
  }
  const count = () => drawDots(number, String(held.filter(Boolean).length));

  /** Put all of them where they are by now. The hollows go round, and so do the files in them. */
  function place() {
    hollows.forEach((hollow, n) => { hollow.style.translate = spot(n).map((far) => `${(far * size).toFixed(1)}px`).join(" "); });
    for (const file of files) {
      if (file.item.classList.contains("held")) continue;
      const goal = at(file) < 0 ? beside(file.i) : spot(at(file)), gone = still.matches || !file.from ? 1 : Math.min(1, (performance.now() - file.since) / FLIGHT);
      const eased = gone < .5 ? 4 * gone ** 3 : 1 - (2 - 2 * gone) ** 3 / 2;
      if (gone === 1) file.from = null;
      put(file, goal.map((far, i) => (gone === 1 ? far : file.from[i] + (far - file.from[i]) * eased)));
    }
  }
  function put(file, [right, down]) {
    file.place = [right, down];
    file.item.style.translate = `${(ring.offsetLeft + ring.offsetWidth / 2 + (right - .5) * size).toFixed(1)}px ${(ring.offsetTop + ring.offsetHeight / 2 + (down - .5) * size).toFixed(1)}px`;
  }

  /** From now on it belongs in that hollow, or beside the ring, and flies there. */
  function send(file, n) {
    if (at(file) >= 0) held[at(file)] = null;
    if (n >= 0) held[n] = file;
    file.from = file.place;
    file.since = performance.now();
    file.item.ariaLabel = `${file.name}, on ${n < 0 ? "MacBook. Send it" : "Windows PC. Take it back"}`;
    if (still.matches) place();
  }

  /** Have it fly to that hollow, or back out. */
  function move(file, n) {
    send(file, n);
    if (still.matches) { count(); return; }
    if (n >= 0) aim(n);
    file.item.style.zIndex = 20;
    file.item.firstChild.animate([{}, { translate: "0 -45%", scale: 1.06, offset: .45 }, {}], { duration: FLIGHT, easing: "ease-in-out" });
    setTimeout(() => {
      if (file.item.classList.contains("held")) return; // caught on its way
      file.item.style.zIndex = 1;
      count();
      if (hollows[n]?.classList.contains("next")) aim();
      const { left, top, width } = file.item.getBoundingClientRect();
      if (at(file) >= 0) file.orb.press({ clientX: left + width / 2, clientY: top + width / 2 });
    }, FLIGHT);
  }

  const middle = (one) => { const { left, top, width, height } = one.getBoundingClientRect(); return [left + width / 2, top + height / 2]; };
  const apart = (one, other) => { const [a, b] = middle(one), [x, y] = middle(other); return Math.hypot(a - x, b - y); };
  /** The free hollow nearest to a file, or -1. */
  const nearest = ({ item }) => held.flatMap((one, n) => (one && one.item !== item ? [] : [n])).sort((a, b) => apart(hollows[a], item) - apart(hollows[b], item))[0] ?? -1;
  /** The same for one that is dragged, if it is over the ring. */
  const under = (file) => (apart(ring, file.item) < ring.offsetWidth / 2 + size * .3 ? nearest(file) : -1);

  const next = (after) => { clearTimeout(timer); if (seen && !still.matches) timer = setTimeout(step, after); };
  function step() {
    // From both ends in turn, and each from its own side, so that both sides empty alike.
    const n = [0, 6, 1, 7, 2, 8, 3, 9, 4, 10, 5, 11].find((n) => !held[n]) ?? -1;
    if (n >= 0) {
      const waiting = files.filter((file) => at(file) < 0);
      const right = ((n / 12 + turn) % 1 + 1) % 1 < .4999;
      move(waiting.find((file) => file.i < 6 === right) || waiting[0], n);
      if (held.includes(null)) next(1300);
      else {
        // A last ripple goes round, as all of them are there.
        held.forEach((file, i) => setTimeout(() => { const [clientX, clientY] = middle(file.item); file.orb.press({ clientX, clientY }); }, 1300 + i * 90));
        next(4800);
      }
    } else {
      files.forEach((file, i) => setTimeout(() => { if (!file.item.classList.contains("held")) move(file, -1); }, i * 70));
      next(3400);
    }
  }

  for (const file of files) {
    const { item } = file, press = () => { move(file, at(file) < 0 ? nearest(file) : -1); next(6000); };
    let from, far, start;
    item.onpointerdown = (e) => {
      if (e.button) return;
      item.setPointerCapture(e.pointerId);
      [from, far, start] = [[e.clientX, e.clientY], 0, file.place];
      clearTimeout(timer);
    };
    item.onpointermove = (e) => {
      if (!from) return;
      const by = [e.clientX - from[0], e.clientY - from[1]];
      far = Math.max(far, Math.hypot(...by));
      if (far < 5) return;
      item.classList.add("held");
      put(file, by.map((moved, i) => start[i] + moved / size));
      item.style.zIndex = 30;
      aim(under(file));
    };
    item.onpointerup = item.onpointercancel = (e) => {
      if (!from) return;
      from = null;
      item.classList.remove("held");
      if (far < 5) { if (e.type === "pointerup") press(); else next(6000); return; }
      const n = under(file);
      send(file, n);
      item.style.zIndex = 1;
      aim();
      count();
      next(6000);
    };
    item.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); press(); } };
  }
  files.forEach((file) => send(file, { 0: 0, 6: 6 }[file.i] ?? -1)); // two are there already, so that it shows at once what this is
  files.forEach((file) => { file.from = null; });
  count();
  node.append(...files.map((file) => file.item));
  ride(node, { gone: 0, drift: 0, pull: .4 }, (gone) => { turn = gone; place(); });
  new ResizeObserver(() => { size = hollows[0].offsetWidth; place(); }).observe(node);
  whenSeen(node, (now) => { if (now !== seen) { seen = now; next(1200); } }, .4);
}

/** The large page has both ways that sound can go, files on their way, and the scenes. */
function colourWide() {
  document.querySelector(".routes").append(route(["Playing on", "Heard on"], 11, colours, { notes: BEAT, level: .5 }),
    route(["Microphone on", "Used on"], 31, colours.slice(2), { notes: TALK, level: .3, swapped: true }));
  sorting($("tray"));
  fillTray();
  const ring = document.querySelector("#switch .orbit");
  // Whether the ring is on the screen counts for all of them: Safari loses sight of single ones that go round in space.
  ring.append(...SCENES.map((one) => scene(one, ring)));
  orbit(ring, { wide: .56, deep: 1.9, tilt: .17, gone: 0, drift: .022, pull: .1 });
}

/** Something that moves on by itself while it is on the screen: faster while the page is scrolled down, and back while it is
    scrolled up. place(gone) puts it where it is then. drift is how much further it gets in a second by itself, and pull how
    strongly scrolling takes it along. The function that comes back puts it there again, after its size has changed. */
function ride(node, { gone, drift, pull }, place) {
  let pulled = 0, last = 0, from = 0, seen = false;
  function step(time) {
    if (!seen) return;
    const past = Math.min(.1, (time - last) / 1000);
    if (past > 0) {
      const scrolled = (scrollY - from) / past / innerHeight; // screens a second
      pulled += (within(scrolled * .9 - (scrolled < 0 ? .3 : 0), -3, 3) - pulled) * (1 - Math.exp(-past * 7));
      gone += (drift + pull * pulled) * past;
      [last, from] = [time, scrollY];
      place(gone);
    }
    requestAnimationFrame(step);
  }
  whenSeen(node, (now) => {
    if (now === seen || still.matches) return;
    seen = now;
    [last, from, pulled] = [performance.now(), scrollY, 0];
    if (seen) requestAnimationFrame(step);
  });
  return () => { seen &&= !still.matches; place(gone); };
}

/** What is in there goes round in space, on a circle that is seen a little from above. wide is how far it is from the middle of
    that circle to its edge, in widths of the node, and deep how far away one looks at it from, in such distances: the closer,
    the smaller are those at the back. tilt is how much one looks from above. */
function orbit(node, { wide, deep, tilt, ...how }) {
  const items = [...node.children];
  let far = 0;
  const place = ride(node, how, (gone) => items.forEach((item, i) => {
    const turn = 2 * Math.PI * (gone + i / items.length), front = Math.cos(turn);
    item.style.transform = `translate3d(${(Math.sin(turn) * far).toFixed(1)}px, ${(front * far * tilt).toFixed(1)}px, ${((front - 1) * far).toFixed(1)}px)`;
    item.style.setProperty("--near", ((front + 1) / 2).toFixed(3));
    item.classList.toggle("back", front < -.2);
  }));
  const start = () => {
    far = node.clientWidth * wide;
    node.style.perspective = far * deep + "px";
    place();
  };
  new ResizeObserver(start).observe(node); // the first time once it is on the page
  still.addEventListener("change", start);
}

/** A row without an end, that goes to the right. The style says how wide an item is, and apart how many of those it is from one
    to the next. How far they have come is in widths of the row. */
function roll(row, apart, gone, drift, pull) {
  const items = [...row.children];
  let width = 0, one = 0;
  const place = ride(row, { gone, drift, pull }, (gone) => {
    const every = one * apart, whole = items.length * every;
    items.forEach((item, i) => {
      item.style.translate = `${((((gone * width + i * every) % whole + whole) % whole) - one).toFixed(1)}px 0`;
    });
  });
  const start = () => {
    row.classList.toggle("rolls", !still.matches);
    if (still.matches) { for (const item of items) item.style.translate = ""; return; }
    [width, one] = [row.clientWidth, items[0].offsetWidth];
    place();
  };
  start();
  still.addEventListener("change", start);
  addEventListener("resize", start);
}

let fetched;
const orbs = () => fetched ??= new Promise((done) => document.head.append(el("script", { src: $("phone").dataset.src, onload: done })));

const coloured = {}; // which of the two pages has them
function open() {
  const page = narrow.matches ? "phone" : "wide";
  if (coloured[page]) return;
  coloured[page] = true;
  if (page === "phone") {
    orbs().then(colourPhone);
    $("screens").scrollLeft = ($("screens").scrollWidth - $("screens").clientWidth) / 2; // the third of five first
  } else {
    new IntersectionObserver((all, watch) => { // shortly before it comes into view, or once it has been passed
      if (all.at(-1).isIntersecting) { watch.disconnect(); orbs().then(colourWide); }
    }, { rootMargin: "99999px 0px 100% 0px" }).observe($("send"));
  }
}
narrow.addEventListener("change", open);
open();

whenSeen($("copied"), (seen) => $("copied").classList.toggle("play", seen), .5);

/* A groove of the tray opens when the button on top of it is pressed. */

const capsules = [...document.querySelectorAll(".capsule")], grooves = capsules.map((one) => one.firstElementChild);
const LIFT = .24; // the part of its way in which the orb goes over to the groove; then it rolls down
let roller, rolling = [];

/** The orb goes from where it is to the top of the open groove, or the first time comes out of its button, and rolls down. */
function rollDown() {
  const n = capsules.findIndex((one) => one.classList.contains("open")), one = capsules[n], groove = grooves[n];
  if (!roller || n < 0) return;
  const { node } = roller;
  if (!node.parentNode) groove.closest(".capsules").append(node);
  const was = getComputedStyle(node).translate;
  for (const each of rolling) each.cancel();
  rolling = [];
  roller.wear(one.dataset.orb);
  const top = groove.offsetTop + 5, x = groove.offsetLeft + 5, down = groove.offsetHeight - groove.offsetWidth;
  const at = (y) => `${x}px ${top + y}px`;
  const first = !node.style.translate, [fromX, fromY] = was.split(" ").map(parseFloat);
  node.style.translate = at(down);
  if (still.matches) return;
  const how = { duration: 1700, fill: "backwards" }, roll = "cubic-bezier(.45, .05, .35, 1)", over = "cubic-bezier(.4, 0, .3, 1)";
  const hop = first ? [{ translate: at(0), scale: 0, easing: over }]
    : [{ translate: `${fromX}px ${fromY || 0}px`, scale: 1, easing: over }, { scale: 1.14, offset: LIFT / 2, easing: over }];
  const ride = node.animate([...hop, { translate: at(0), scale: 1, offset: LIFT, easing: roll }, { translate: at(down), scale: 1 }], how);
  rolling = [ride, one.animate([{ "--at": 0 }, { "--at": 0, offset: LIFT, easing: roll }, { "--at": 1 }], how)];
  // Its colours go round with it.
  const [aside, before] = roller.gone;
  const turn = () => {
    if (rolling[0] !== ride || ride.playState !== "running") return;
    const y = parseFloat(getComputedStyle(node).translate.split(" ")[1]) - top;
    if (ride.currentTime > LIFT * how.duration) roller.gone = [aside, before + 1.6 * y / node.offsetWidth];
    roller.draw();
    requestAnimationFrame(turn);
  };
  turn();
}

/** The orb is there for the first press. */
function fillTray() {
  const tray = grooves[0].closest(".capsules");
  roller = ball(37, capsules[0].dataset.orb, tray);
  rollDown(); // someone was faster
  new ResizeObserver(() => { // where it lies then
    const groove = grooves[capsules.findIndex((one) => one.classList.contains("open"))];
    if (groove) roller.node.style.translate = `${groove.offsetLeft + 5}px ${groove.offsetTop + 5 + groove.offsetHeight - groove.offsetWidth}px`;
  }).observe(tray);
}

for (const [n, one] of capsules.entries()) {
  grooves[n].querySelector("button").addEventListener("click", () => {
    one.classList.remove("open");
    one.offsetWidth; // so that all of it starts anew when it was open already
    for (const each of capsules) {
      each.classList.toggle("open", each === one);
      each.querySelector("button").setAttribute("aria-expanded", each === one);
    }
    rollDown();
  });
}

/** The code counts on every second while it is on screen, like a digital clock. Only the dots that differ change. */
{
  const code = $("code");
  let number = 482915, clock;
  const digits = [...drawDots(code, "482 915", "A pairing code of six digits").children].filter((glyph) => glyph.childElementCount);
  for (const glyph of digits) {
    glyph.replaceChildren(...Array.from({ length: 35 }, (_, i) => svg("circle", { cx: (i % 5) * 10 + 5, cy: Math.floor(i / 5) * 10 + 5, r: 3.7 })));
  }
  const show = () => [...String(number)].forEach((digit, n) => [...GLYPHS[digit].replaceAll(" ", "")].forEach((dot, i) => {
    digits[n].children[i].classList.toggle("off", dot === "0");
  }));
  show();
  let revealed = false;
  new IntersectionObserver((all) => {
    clearInterval(clock);
    if (!all.at(-1).isIntersecting) return;
    if (!revealed) reveal(code.children, 24, 200);
    revealed = true;
    if (!still.matches) clock = setInterval(() => { number = number === 999999 ? 100000 : number + 1; show(); }, 1000);
  }, { threshold: .6 }).observe(code);
}
