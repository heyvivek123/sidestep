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
const strength = (t) => (t < .12 ? t / .12 * (2 - t / .12) : t < .4 ? 1 : (1 - (t - .4) / .6) ** 1.5);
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
      g.globalAlpha = strength(t);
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
const close = innerWidth > 1020; // on a wide page they stand near its middle
const small = matchMedia("(max-width: 800px)");
const START = small.matches ? { pc: { x: .33, y: .33, yaw: .34 }, mac: { x: .69, y: .64, yaw: -.46 } }
  : { pc: { x: close ? .365 : .27, y: .42, yaw: .3 }, mac: { x: close ? .64 : .74, y: .46, yaw: -.42 } };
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
  if (!small.matches || still.matches || scrollY > innerHeight * 1.2) return;
  const gone = within(scrollY / innerHeight, 0, 1);
  for (const { device, id } of Object.values(computers)) {
    device.goal = gone < .01 ? null : { yaw: device.rest.yaw + (id === "pc" ? 1.5 : -1.5) * gone, pitch: device.rest.pitch + .35 * gone };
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

const arriving = [...document.querySelectorAll(`${innerWidth > 1020 ? "" : ".tour h2, #app, "}.more h2, .card, .private h2, .private p, .get > *`)];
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
  new IntersectionObserver(([s]) => {
    if (s.isIntersecting && inside.offsetWidth && !inside.src) inside.src = inside.dataset.src;
  }, { rootMargin: "60% 0px" }).observe(node);
  new IntersectionObserver(([s]) => { near = s.isIntersecting; seen(); }).observe(node);
  return inside;
}
frame(document.querySelector(".quick"));

/* Scrolling goes through the pages of the app */

const tour = document.querySelector(".tour"), chapters = [...document.querySelectorAll("#chapters li")], tabs = [...document.querySelectorAll("#chapters h3 button")];
let chapter = 0;
/** The app in its narrow window on a phone, and as wide as on a computer elsewhere. */
const app = frame($("app"), (room) => (innerWidth > 1020 ? 1280 : Math.max(390, room)), () => {
  inFrame(app).go(tabs[chapter].dataset.page);
  new ResizeObserver(through).observe(app.contentDocument.querySelector(".page")); // a page has its height only once it is drawn
});
const pin = document.querySelector(".tour-pin");
const pinned = () => getComputedStyle(pin).position === "sticky";
const step = () => (tour.offsetHeight - pin.offsetHeight) / chapters.length;

/** On a phone, scrolling also moves down the page of the app. What it says above that stays out of sight, as this page says it too. */
function through() {
  const head = innerWidth <= 1020 && pinned() && inFrame(app) && [...app.contentDocument.querySelectorAll(".page header")].find((one) => one.offsetHeight);
  if (!head) return;
  const room = app.contentDocument.documentElement.scrollHeight - app.contentWindow.innerHeight;
  const from = Math.min(room, head.getBoundingClientRect().bottom + 4 + app.contentWindow.scrollY), part = within((scrollY - tour.offsetTop) / step() - chapter, 0, 1);
  app.contentWindow.scrollTo(0, from + Math.min(room - from, 320) * within((part - .3) / .55, 0, 1));
}

function follow() {
  if (!pinned()) return;
  const now = within(Math.floor((scrollY - tour.offsetTop) / step()), 0, chapters.length - 1);
  if (now === chapter) return through();
  chapter = now;
  quiet();
  if (narrow.matches) reveal([talk], 24, 400);
  chapters.forEach((li, i) => {
    li.classList.toggle("now", i === now);
    tabs[i].setAttribute("aria-expanded", i === now);
  });
  reveal([chapters[now].querySelector("p")], 24, 120);
  inFrame(app)?.go(tabs[now].dataset.page);
  through();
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
  talk.hidden = !navigator.mediaDevices?.getUserMedia || (innerWidth <= 1020 && tabs[chapter].dataset.page !== "sound");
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

const narrow = matchMedia("(max-width: 1020px)");
const placeTalk = () => {
  if (narrow.matches) $("app").append(talk); else chapters.find((li) => li.querySelector("[data-page=sound]")).querySelector("p").append(talk);
  quiet();
};
narrow.addEventListener("change", placeTalk);
placeTalk();
// On a phone the window lets fingers through to scroll the page, so a tap is passed on.
$("app").addEventListener("click", (e) => {
  if (!narrow.matches || talk.contains(e.target)) return;
  const { left, top, width } = app.getBoundingClientRect(), scale = width / app.offsetWidth;
  inFrame(app)?.press((e.clientX - left) / scale, (e.clientY - top) / scale);
});

addEventListener("scroll", follow, { passive: true });
follow();
/** Where all the pages are shown below each other, their names are headings and there is nothing to press. */
const wide = matchMedia("(min-width: 1021px), (min-height: 500px)");
const head = () => tabs.forEach((tab, i) => chapters[i].firstElementChild.replaceChildren(wide.matches ? tab : tab.textContent));
wide.addEventListener("change", head);
head();

tabs.forEach((tab, i) => {
  tab.onclick = () => scrollTo({ top: tour.offsetTop + step() * (i + (innerWidth > 1020 ? .3 : .15)), behavior: still.matches ? "auto" : "smooth" });
});

/* On a phone the cards are a row to swipe, and these dots say which one it is. */
{
  const row = document.querySelector(".cards"), spots = document.createElement("div");
  spots.className = "spots";
  spots.ariaHidden = "true";
  spots.append(...[...row.children].map(() => document.createElement("i")));
  row.after(spots);
  const mark = () => {
    const at = row.scrollWidth > row.clientWidth ? row.scrollLeft / (row.scrollWidth - row.clientWidth) : 0;
    [...spots.children].forEach((spot, i, all) => spot.classList.toggle("now", i === Math.round(at * (all.length - 1))));
  };
  row.addEventListener("scroll", mark, { passive: true });
  mark();
}

/* The cards that show what they are about, once when they come into view and again under the mouse */

/** Call draw with 0 to 1 over this many milliseconds. */
function play(ms, draw) {
  if (still.matches) { draw(1); return Promise.resolve(); }
  return new Promise((done) => {
    const start = performance.now();
    requestAnimationFrame(function tick(time) {
      const t = within((time - start) / ms, 0, 1);
      draw(t);
      if (t < 1) requestAnimationFrame(tick); else done();
    });
  });
}

function drawGauge(canvas, value) {
  const s = sheet(canvas);
  if (!s) return;
  const { g, width, height } = s, at = (v) => height - 40 - ((v - 10) / 40) * (height - 80);
  g.fillStyle = g.strokeStyle = getComputedStyle(canvas).color;
  g.font = "500 15px Urbanist, sans-serif";
  g.textBaseline = "middle";
  for (let v = 10; v <= 50; v += 2) {
    const long = v % 10 === 0;
    g.globalAlpha = long ? 1 : .6;
    g.lineWidth = long ? 1.6 : 1;
    line(g, [[width * .62 - (long ? 8 : 0), at(v)], [width * .62 + 14, at(v)]]);
    if (long) g.fillText(v + "%", 14, at(v));
  }
  g.globalAlpha = 1;
  g.lineWidth = 1.6;
  line(g, [[width * .4, at(value)], [width - 12, at(value)]]);
  dot(g, width * .62, at(value), 12, "rgb(220 247 43 / .4)");
  dot(g, width * .62, at(value), 6.5, "#dcf72b");
}

const shows = {
  "lock-card": () => 2600,
  "copy-card": () => 1200,
  "power-card": (card) => play(2600, (t) => {
    const left = 41 - 21 * (1 - (1 - t) ** 2), low = Math.round(left) <= 20;
    drawDots($("charge"), Math.round(left) + "%");
    drawGauge(card.querySelector(".gauge canvas"), left);
    const state = card.querySelector(".badge"), text = low ? "Low power is on" : "Low power is off";
    if (state.textContent !== text) { state.textContent = text; reveal([state], 10); }
    state.classList.toggle("on", low);
  }),
  "update-card": (card) => play(2600, (t) => {
    drawDots($("minutes"), String(Math.min(5, Math.floor(t * 5.02))));
    drawBurst(card.querySelector(".dial canvas"), t);
  }),
};
for (const card of document.querySelectorAll("[data-plays]")) {
  const show = shows[[...card.classList].find((name) => shows[name])];
  let playing = false;
  const start = async () => {
    if (playing) return;
    playing = true;
    card.classList.add("play");
    const busy = show(card);
    await (typeof busy === "number" ? wait(busy) : busy);
    card.classList.remove("play");
    playing = false;
  };
  new IntersectionObserver(([s], watch) => { if (s.isIntersecting) { watch.disconnect(); start(); } }, { threshold: .5 }).observe(card);
  card.addEventListener("pointerenter", (e) => e.pointerType !== "touch" && start());
}
drawDots($("charge"), "20%");
drawDots($("minutes"), "5");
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
  new IntersectionObserver(([s]) => {
    clearInterval(clock);
    if (!s.isIntersecting) return;
    if (!revealed) reveal(code.children, 24, 200);
    revealed = true;
    if (!still.matches) clock = setInterval(() => { number = number === 999999 ? 100000 : number + 1; show(); }, 1000);
  }, { threshold: .6 }).observe(code);
}
