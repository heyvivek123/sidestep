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
const narrow = matchMedia("(max-width: 1020px)"), small = matchMedia("(max-width: 640px)"); // a phone or tablet, and a phone alone
const START = narrow.matches ? { pc: { x: .36, y: .37, yaw: .34 }, mac: { x: .66, y: .63, yaw: -.46 } }
  : { pc: { x: .365, y: .42, yaw: .3 }, mac: { x: .64, y: .46, yaw: -.42 } };
const computers = {};
let on = null, own = false, round = 0, front = 1;

Device.hurried = narrow.matches ? 560 : 680; // less fine while they turn, which nobody sees, but which must stay smooth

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
    const draw = this.device.draw.bind(this.device);
    let seen = true; // nothing is drawn out of sight
    this.device.draw = (hurried) => { if (seen) draw(hurried); };
    whenSeen(stage, (now) => { seen = now; this.device.draw(this.device.moving); });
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

const arriving = [...document.querySelectorAll((narrow.matches ? ".balls > header > *, .shots > :not(.screens), " : "") + ".more h2, .capsules, .private h2, .private > p, .tag, .get > *")];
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
  let near = false, scale = 1; // whether any of it can be seen, and how large
  const fit = () => {
    if (!wide) return;
    const across = wide(node.clientWidth);
    scale = node.clientWidth / across;
    Object.assign(inside.style, { width: across + "px", height: node.clientHeight / scale + "px", scale: String(scale) });
  };
  addEventListener("look", () => inFrame(inside)?.look(document.documentElement.dataset.theme));
  const seen = () => inFrame(inside)?.seen(near, scale);
  new ResizeObserver(() => { fit(); seen(); }).observe(node);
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
// As narrow as the app can be with all of a page in sight, so that its words are as large as they can be. In a low window
// they would get too small for that: there, only the longest page scrolls.
const fits = (wide, high) => Math.max(1121, wide, wide * (high < 560 ? 750 : 800) / high);
const app = frame($("app"), (wide) => fits(wide, $("app").clientHeight), () => inFrame(app).go(tabs[chapter].dataset.page));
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

// The three scenes that Rybbon starts with, and what someone may have added, up to the twelve there is room for. Each has its own colours.
const SCENES = [
  ["Call", "ember", 52], ["Work", "green", 67], ["Movie night", "pink", 41], ["Gaming", "lagoon", 23],
  ["Focus", "amber", 14], ["Music", "violet", 35], ["Reading", "meadow", 72], ["Podcast", "garnet", 29],
  ["Study", "teal", 11], ["Party", "citrus", 58], ["Late night", "graphite", 46], ["Streaming", "aurora", 83],
];
const scene = ([name, look, seed], place) => el("div", {}, ball(seed, look, place).node, el("b", { textContent: name }));

/** The colours of the orbs for sound, new with every visit: one of each row, so that no two look alike, in any order. */
const any = (list) => list.splice(Math.floor(Math.random() * list.length), 1)[0];
const rows = [["teal", "lagoon"], ["sunset", "ember", "amber", "citrus"], ["green", "meadow", "aurora"], ["violet", "pink", "garnet", "graphite"]];
const colours = Array.from({ length: 4 }, () => any(any(rows)));

/** Two computers and what goes from the first to the second. The button swaps them, as in the app. */
function route(texts, seed, [pc, mac], swapped) {
  const looks = { "Windows PC": pc, MacBook: mac }, node = el("div", { className: "ends" });
  let names = Object.keys(looks), turns = 0;
  if (swapped) names.reverse();
  const ends = texts.map((text, i) => {
    const end = { orb: ball(seed + i * 7.3, looks[names[i]], node, true), name: el("b", { textContent: names[i] }) };
    node.append(el("div", {}, end.orb.node, el("span", { className: "soft", textContent: text }), end.name));
    return end;
  });
  const swap = el("button", { type: "button", ariaLabel: "Swap the two computers", title: "Swap" });
  swap.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 8.5h14M14.5 4.5l4 4-4 4M19.5 15.5h-14M9.5 11.5l-4 4 4 4"/></svg>';
  swap.onclick = () => {
    names.reverse();
    swap.firstChild.style.rotate = ++turns * 180 + "deg";
    ends.forEach(({ orb, name }, i) => { orb.wear(looks[names[i]], null); name.textContent = names[i]; });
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
  let timer, seen = false, size = 0, center = [0, 0], turn = 0; // how often the ring has gone round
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
  /** Where a file waits: on a large screen in two columns at the edge of the page, one half on the right and the other straight across from it. */
  function beside(i) {
    if (small.matches) { // in two rows below the ring, the first to leave at the ends
      const column = [0, 5, 1, 4, 2, 3][i % 6];
      return [((i < 6 ? column : 5 - column) - 2.5) * 1.166, 3.9 + (i < 6 ? 0 : 1.166)];
    }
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
    file.item.style.translate = [right, down].map((far, i) => `${(center[i] + (far - .5) * size).toFixed(1)}px`).join(" ");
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
  ride(node, { gone: 0, drift: 0, pull: .4 }, (gone) => {
    if (Math.abs(gone - turn) < 1e-5 && !files.some((file) => file.from)) return; // all of it lies still
    turn = gone;
    place();
  });
  new ResizeObserver(() => {
    size = hollows[0].offsetWidth;
    center = [ring.offsetLeft + ring.offsetWidth / 2, ring.offsetTop + ring.offsetHeight / 2];
    place();
  }).observe(node);
  whenSeen(node, (now) => { if (now !== seen) { seen = now; next(1200); } }, .4);
}

/** Two computers as orbs, and a button for each that makes it the second screen of the other. Then the screens come out of a blur
    around the orbs, and that of the main one grows like water until it covers both, for they are one desk now. The mouse goes
    into them, and from one to the other as it does with Rybbon. */
function extend(node) {
  const stand = node.querySelector(".stand"), buttons = [...node.querySelectorAll(".use button")];
  const AT = { pc: [264, 166, 500, 300], mac: [742, 219, 420, 258] }; // the middle of each screen, and its size, as in site.css
  const [SIZE, LEVEL, ALL] = [250, 178, [483, 180, 1230]]; // of the orbs, how high both are, and where the one that covers all is
  const parts = {}, picked = { pc: any(["teal", "lagoon", "violet"]), mac: any(["sunset", "ember", "citrus"]) };
  for (const id of ["pc", "mac"]) {
    const own = el("div", { className: "flood" }), other = el("canvas", { className: "flood" }), orb = ball(id === "pc" ? 23 : 35, picked[id], node);
    own.append(orb.node);
    const over = orb.node.onpointermove;
    orb.node.onpointermove = (e) => { if (!shown) over(e); }; // in the screens the mouse leaves smaller ripples
    const view = el("div", { className: id }, el("div", { className: "soft-edge" }, own), el("div", { className: "soft-edge" }, other));
    view.insertAdjacentHTML("beforeend", '<svg class="inner" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 2.6v16.6l4.4-4 2.8 6.3 2.9-1.3-2.8-6.2h6z"/></svg>');
    const [shell, frame] = [el("div", { className: "shell " + id }), el("div", { className: "ring-of " + id })];
    parts[id] = { own, other, orb, view, shell, frame, arrow: view.lastChild, kicked: -9 };
    stand.append(shell, view, frame);
    // The other screen shows the same picture, so it is only copied.
    const draw = orb.draw.bind(orb);
    orb.draw = () => { draw(); if (id === main && swell) copy(); };
  }
  let main = null, next = null, shown = 0, swell = 0, clock = 0, last = 0, drawn = 0, born = 0, wound = 0, wind = 1, going = false, seen = false, fit = 1;

  function copy() {
    const from = parts[main].orb.canvas, { other } = parts[OTHER[main]];
    if (other.width !== from.width) other.width = other.height = from.width;
    const g = other.getContext("2d");
    g.globalCompositeOperation = "copy";
    if (from.width) g.drawImage(from, 0, 0);
  }

  const mix = (a, b, t) => a + (b - a) * t, gentle = (t) => (t < .5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2);
  /** A drop: a circle in the middle of a flood, whose edge is never quite still. */
  const drop = (r, wave) => `polygon(${Array.from({ length: 72 }, (_, i) => {
    const a = i / 36 * Math.PI, far = r * (1 + wave * (.55 * Math.sin(2 * a + clock * 1.7) + .3 * Math.sin(3 * a - clock * 2.3) + .15 * Math.sin(5 * a + clock * 1.2)));
    return `${(260 + far * Math.cos(a)).toFixed(1)}px ${(260 + far * Math.sin(a)).toFixed(1)}px`;
  }).join()})`;
  /** Put a flood there, seen from the corner of its screen. Its edge waves, and is soft while it is on its way. */
  function pour(flood, [x, y, wide, stretch = 0], [cx, cy, w, h], wave, busy) {
    const full = wide * (1 + wave * 1.5), [across, down] = [full * (1 + stretch), full * (1 - stretch)];
    flood.style.transform = `translate(${x - across / 2 - cx + w / 2}px, ${y - down / 2 - cy + h / 2}px) scale(${across / 520}, ${down / 520})`;
    flood.style.clipPath = wave ? drop(260 * wide / full, wave) : "";
    flood.parentNode.style.filter = busy > .03 ? `blur(${(12 * busy).toFixed(1)}px)` : "";
  }
  /** The first time they are seen they come in from both sides, one shortly after the other, and grow a little too large at first. */
  function arrived(id) {
    if (still.matches) return 1;
    const t = within((clock - born - (id === "pc" ? .1 : .28)) / 1.3, 0, 1);
    return born && t < 1 ? (t ? 1 - 2 ** (-9 * t) * Math.cos(t * 7.5) : 0) : born ? 1 : 0;
  }
  /** What is left of its last knock: it shakes like jelly and calms down. */
  const jelly = ({ kicked }) => Math.exp(-2.4 * (clock - kicked));

  /** How much of what happens between these two moments has happened. It begins and ends slowly. */
  const slow = (from, to) => (1 - Math.cos(Math.PI * within((shown - from) / (to - from), 0, 1))) / 2;

  function lay() {
    const see = slow(0, .8), big = gentle(swell), busy = swell > 0 && swell < 1 ? Math.sin(Math.PI * swell) ** .8 : 0;
    const places = {}, loose = still.matches ? 0 : 1 - .85 * see; // how freely they float
    const aside = (id) => (id === "pc" ? -52 : 52) * (1 - slow(.1, 1)); // the screens come together from both sides
    for (const id in parts) {
      const [x, y] = AT[id], first = id === main, left = id === "pc" ? -1 : 1, { kicked } = parts[id], shake = jelly(parts[id]), here = arrived(id);
      const back = Math.sin(Math.PI * gentle(within((clock - wound) / wind, 0, 1))) * (1 - big); // the main one draws back and gets small before it bursts out
      const near = main && !first ? gentle(within(big * 2.4, 0, 1)) : 0; // and the other one makes way for it
      const along = x + loose * 15 * Math.sin(clock * .9 + left) + 160 * left * (1 - here) + (first ? 34 * left * back : 58 * left * near);
      const level = mix(LEVEL, y, see) + loose * 15 * Math.sin(clock * 1.35 + left * 1.2);
      const size = SIZE * (1 - .11 * see) * Math.max(.001, here) * (1 + loose * .055 * Math.sin(clock * 1.1 - left * 1.6)) * (1 - .12 * shake * Math.cos(9 * (clock - kicked))) * (first ? 1 - .2 * back : 1 - .3 * near);
      const squeeze = .09 * shake * Math.sin(9 * (clock - kicked));
      places[id] = first ? [mix(along, ALL[0], big), mix(level, ALL[1], big), size * (ALL[2] / size) ** big, squeeze * (1 - big)] : [along, level, size, squeeze];
    }
    const room = 130 * Math.max(0, 1 - see * 1.1); // nothing is cut off before its screen is there
    for (const id in parts) {
      const { own, other, view, shell, frame } = parts[id], first = id === main;
      // First the glass, like a light behind the orb, then the frame around it, and the foot comes down from it at last.
      for (const [one, from, to] of [[shell, 0, .75], [frame, .2, .9]]) {
        const there = slow(from, to);
        Object.assign(one.style, { opacity: there, translate: aside(id) + "px", scale: .8 + .2 * slow(0, .9), filter: there < 1 ? `blur(${((1 - there) * 26).toFixed(1)}px)` : "" });
      }
      shell.style.setProperty("--foot", slow(.55, 1));
      const [x, ...rest] = AT[id], at = [x + aside(id), ...rest];
      view.style.translate = aside(id) + "px";
      view.style.clipPath = `inset(${-room}px round ${20 + room}px)`;
      own.hidden = !first && swell === 1; // covered, so it need not be drawn
      other.hidden = first || !swell;
      const wave = still.matches ? 0 : .016 + .05 * jelly(parts[id]);
      pour(own, places[id], at, first ? Math.max(wave * (1 - big), .085 * busy) : wave, first ? busy : 0);
      if (!other.hidden) pour(other, places[main], at, .085 * busy, busy);
    }
  }

  function step(time) {
    going = seen && !still.matches;
    if (!going) return;
    const past = within((time - last) / 1000, 0, .05), before = swell; // the first time can lie before the start
    last = time;
    clock += past;
    const on = next && next === main;
    const towards = (v, up, seconds) => within(v + (up ? past : -past) / seconds, 0, 1);
    if (on) {
      shown = towards(shown, true, 1.7);
      if (shown > .52 && clock - wound > wind * .55) swell = towards(swell, true, 1.9);
    } else {
      swell = towards(swell, false, 1.6);
      if (before && !swell) for (const id in parts) parts[id].kicked = clock; // it is a ball again, and still shakes
      if (!next && swell < .3) shown = towards(shown, false, 1.3);
      if (!swell && (next || !shown)) {
        main = next;
        [wound, wind] = [clock, .95]; // the other one draws back now
      }
    }
    // Their colours turn over, and those of the main one stream towards the second screen: quickly while they flow in, then calmly.
    for (const id in parts) {
      const { orb } = parts[id];
      orb.time += past * .9;
      if (id === main) orb.gone = [orb.gone[0] + (id === "pc" ? -1 : 1) * past * (.13 * swell + .75 * Math.sin(Math.PI * gentle(swell))), orb.gone[1]];
    }
    lay();
    if (swell && time - drawn > 30) {
      drawn = time;
      parts[main].orb.draw();
    }
    requestAnimationFrame(step);
  }
  function start() {
    if (going || !seen || still.matches) return;
    going = true;
    last = performance.now();
    requestAnimationFrame(step);
  }
  whenSeen(node, (now) => { seen = now; start(); });
  whenSeen(node, (now) => { if (now) born ||= clock + .001; }, .35);
  still.addEventListener("change", () => { lay(); start(); });

  /** From now on that one is the second screen, or none is. */
  function use(id) {
    next = id && OTHER[id];
    if (!shown) [main, wound, wind] = [next, clock, 1.6];
    for (const button of buttons) button.setAttribute("aria-pressed", button.parentNode.dataset.id === id);
    if (!next) node.classList.remove("inside");
    if (still.matches) {
      main = next;
      shown = swell = next ? 1 : 0;
      lay();
      if (main) copy();
      return;
    }
    for (const each in parts) {
      parts[each].kicked = clock;
      if (each !== id || !next) parts[each].orb.press();
    }
    start();
  }
  for (const button of buttons) button.onclick = () => use(button.getAttribute("aria-pressed") === "true" ? null : button.parentNode.dataset.id);

  let [atX, atY, way] = [0, 0, 0]; // where the mouse was, and how far it has gone since the last ripple
  // The mouse is in a screen, or behind the edges between the two. Each of them shows the part of the arrow that is on it.
  node.onpointermove = (e) => {
    if (e.pointerType !== "mouse") return;
    const { left, top } = stand.getBoundingClientRect(), x = (e.clientX - left) / fit, y = (e.clientY - top) / fit;
    const on = ([cx, cy, w, h], beside = 0) => Math.abs(x - cx) <= w / 2 + beside && Math.abs(y - cy) <= h / 2;
    const inside = !!next && next === main && swell > .6 && (on(AT.pc) || on(AT.mac) || (on(AT.pc, 18) && on(AT.mac, 18)));
    // It pulls the colours along a little, and leaves ripples as in water.
    if (inside && node.classList.contains("inside") && !still.matches) {
      const { orb } = parts[main], [right, down] = [x - atX, y - atY];
      orb.gone = [orb.gone[0] - right * .0005, orb.gone[1] + down * .0005];
      way += Math.hypot(right, down);
      if (way > 120) {
        way = 0;
        orb.press(e);
        orb.pushes.at(-1).hit.force = .22;
      }
    }
    [atX, atY] = [x, y];
    node.classList.toggle("inside", inside);
    if (inside) for (const id in parts) parts[id].arrow.style.transform = `translate(${x - AT[id][0] + AT[id][2] / 2 - 5.6}px, ${y - AT[id][1] + AT[id][3] / 2 - 2.9}px)`;
  };
  node.onpointerleave = () => node.classList.remove("inside");

  new ResizeObserver(() => node.style.setProperty("--fit", fit = node.clientWidth / 985)).observe(node);
  lay();
}

/** Files on their way, the second screen, both ways that sound can go, and the scenes. */
function colour() {
  document.querySelector(".routes").append(route(["Playing on", "Heard on"], 11, colours),
    route(["Microphone on", "Used on"], 31, colours.slice(2), true));
  sorting($("tray"));
  extend(document.querySelector(".desk"));
  fillTray();
  const ring = document.querySelector("#switch .orbit");
  // Whether the ring is on the screen counts for all of them: Safari loses sight of single ones that go round in space.
  // On a narrow screen there are fewer, on a circle that is wider than the screen, so that they stay large.
  ring.append(...SCENES.slice(0, small.matches ? 8 : 12).map((one) => scene(one, ring)));
  orbit(ring, { wide: () => (small.matches ? .66 : .5), deep: 1.9, tilt: .17, gone: 0, drift: .022, pull: .1, held: holding(ring.parentNode) });
}

/** The two buttons beside something that goes round. While one is held, it goes that way and faster. After that it goes on that
    way as it did before. The function that comes back tells which way it goes, and whether a button is held. */
function holding(node) {
  let way = 1, held;
  for (const button of node.querySelectorAll("[data-way]")) {
    const hold = () => { way = +button.dataset.way; held = button; button.classList.add("held"); };
    const leave = () => { if (held === button) held = null; button.classList.remove("held"); };
    button.onpointerdown = (e) => {
      if (e.button) return;
      button.setPointerCapture(e.pointerId); // so that it counts as let go beside the button too
      hold();
    };
    button.onpointerup = button.onpointercancel = button.onlostpointercapture = button.onkeyup = button.onblur = leave;
    button.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); hold(); } };
    button.oncontextmenu = (e) => e.preventDefault(); // a finger that stays asks for it
  }
  return () => [way, !!held];
}

/** Something that moves on by itself while it is on the screen: faster while the page is scrolled down, and back while it is
    scrolled up. place(gone) puts it where it is then. drift is how much further it gets in a second by itself, and pull how
    strongly scrolling takes it along. held tells which way it goes, and whether it goes faster now. The function that comes back puts it there again, after its size has changed. */
function ride(node, { gone, drift, pull, held = () => [1, false] }, place) {
  let speed = drift, pulled = 0, last = 0, from = 0, seen = false;
  function step(time) {
    if (!seen) return;
    const past = Math.min(.1, (time - last) / 1000);
    if (past > 0) {
      const scrolled = (scrollY - from) / past / innerHeight; // screens a second
      pulled += (within(scrolled * .9 - (scrolled < 0 ? .3 : 0), -3, 3) - pulled) * (1 - Math.exp(-past * 7));
      const [way, fast] = held();
      speed += (way * drift * (fast ? 9 : 1) - speed) * (1 - Math.exp(-past * (fast ? 5 : 2.5))); // it picks up soon, and runs out slowly
      gone += (speed + way * pull * pulled) * past;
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
    const near = Math.round((front + 1) * 100) / 200;
    if (near === item.near) return; // too little to be seen
    item.near = near;
    item.style.setProperty("--near", near);
    item.classList.toggle("back", front < -.2);
  }));
  const start = () => {
    far = node.clientWidth * wide();
    node.style.perspective = far * deep + "px";
    place();
  };
  new ResizeObserver(start).observe(node); // the first time once it is on the page
  still.addEventListener("change", start);
}

/* Shortly before the first of them come into view, or once they have been passed. */
new IntersectionObserver((all, watch) => {
  if (!all.at(-1).isIntersecting) return;
  watch.disconnect();
  document.head.append(el("script", { src: $("send").dataset.src, onload: colour }));
}, { rootMargin: "99999px 0px 100% 0px" }).observe($("send"));

const middlePage = () => { $("screens").scrollLeft = ($("screens").scrollWidth - $("screens").clientWidth) / 2; }; // the third of five first
narrow.addEventListener("change", middlePage);
middlePage();

/* The button on top of a groove lets an orb roll down in it. It stays there, and beside the tray is told what was pressed last. */

const capsules = [...document.querySelectorAll(".capsule")];
// Their colours are new with every visit too: one of each row, all dark enough for the white name on them.
const tints = [["teal", "lagoon"], ["sunset", "dusk"], ["amber", "citrus"], ["green", "aurora", "pine"], ["violet", "garnet", "graphite"]];
for (const one of capsules) {
  one.dataset.orb = any(any(tints));
  one.querySelector(".trail").className = "trail " + one.dataset.orb;
}
let filled; // makes an orb for the capsule, once there can be any

/** An orb comes out of the button and rolls down. */
function rollDown(one) {
  if (!filled || one.orb) return;
  const { node } = one.orb = filled(one), groove = one.firstElementChild;
  groove.append(node);
  if (still.matches) return;
  const rest = groove.offsetHeight - groove.offsetWidth, how = { duration: 1700, fill: "backwards" };
  const over = "cubic-bezier(.4, 0, .3, 1)", roll = "cubic-bezier(.45, .05, .35, 1)", out = .24; // the part of the time in which it comes out
  const ride = node.animate([{ translate: `0 ${-rest}px`, scale: 0, easing: over }, { translate: `0 ${-rest}px`, scale: 1, offset: out, easing: roll }, { translate: "0 0", scale: 1 }], how);
  one.animate([{ "--at": 0 }, { "--at": 0, offset: out, easing: roll }, { "--at": 1 }], how);
  // Its colours go round with it.
  const [aside, before] = one.orb.gone;
  const turn = () => {
    if (ride.playState !== "running") return;
    const left = parseFloat(getComputedStyle(node).translate.split(" ")[1]) || 0;
    one.orb.gone = [aside, before + 1.6 * (rest + left) / node.offsetWidth];
    one.orb.draw();
    requestAnimationFrame(turn);
  };
  turn();
}

function fillTray() {
  filled = (one) => ball(10 + 50 * Math.random(), one.dataset.orb, one.closest(".capsules"));
  capsules.filter((one) => one.classList.contains("full")).forEach(rollDown); // someone was faster
}

for (const one of capsules) {
  one.querySelector("button").addEventListener("click", () => {
    if (narrow.matches && one.orb) { // nothing is told there, so it answers with a ripple
      const { left, top, width } = one.orb.node.getBoundingClientRect();
      one.orb.press({ clientX: left + width / 2, clientY: top + width / 2 });
    }
    for (const each of capsules) {
      each.classList.remove("open");
      each.querySelector("button").setAttribute("aria-expanded", each === one);
    }
    one.offsetWidth; // so that it is told anew when it was open already
    one.classList.add("open", "full");
    rollDown(one);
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
