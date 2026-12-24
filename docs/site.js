"use strict";

const $ = (id) => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

/** As in the app: what arrives comes in from the right, one by one, out of a soft blur. */
function reveal(nodes, distance = 28, delay = 0) {
  if (still) return;
  [...nodes].forEach((node, i) => node.animate(
    [{ translate: `${distance}px 0px`, filter: "blur(6px)", opacity: 0 }, { translate: "0px 0px", filter: "blur(0px)", opacity: 1 }],
    { duration: 700, delay: delay + i * 90, easing: "cubic-bezier(.22, 1, .36, 1)", fill: "backwards" }));
}
reveal(document.querySelectorAll("[data-in]"));

/* The system of the visitor. A phone cannot run Sidestep, so it keeps the plain button. */
const system = navigator.maxTouchPoints > 1 && !/Windows/.test(navigator.userAgent) || /iPhone/.test(navigator.userAgent) ? null : /Mac/.test(navigator.userAgent) ? "Mac" : /Windows/.test(navigator.userAgent) ? "Windows" : null;
if (system) {
  for (const link of document.querySelectorAll("[data-download]")) link.textContent = `Download for ${system}`;
  const first = document.querySelector(`.system[data-system="${system}"]`);
  if (first) first.parentNode.prepend(first);
}

/* Which version the download is */
if ($("version")) {
  fetch("https://api.github.com/repos/heyvivek123/sidestep/releases/latest").then((r) => (r.ok ? r.json() : Promise.reject())).then((release) => {
    const day = new Date(release.published_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
    $("version").textContent = `Version ${release.tag_name.replace("v", "")}, ${day}. `;
  }).catch(() => {}); // the page reads well without it
}

/* Screenshots */
const tabs = [...document.querySelectorAll("[data-shot]")];
async function show(tab) {
  if (tab.getAttribute("aria-selected") === "true") return;
  for (const other of tabs) {
    other.setAttribute("aria-selected", other === tab);
    other.tabIndex = other === tab ? 0 : -1;
  }
  const next = new Image();
  next.src = `img/${tab.dataset.shot}.webp`;
  await next.decode().catch(() => {});
  if (tab.getAttribute("aria-selected") !== "true") return; // another was chosen meanwhile
  $("shot").src = next.src;
  $("shot").alt = tab.dataset.shot === "dark" ? "The Desk page of Sidestep in its dark look" : `The ${tab.textContent} page of Sidestep`;
  $("shot").parentNode.setAttribute("aria-label", tab.textContent);
  reveal([$("shot")], 40);
}
tabs.forEach((tab, i) => {
  tab.onclick = () => show(tab);
  tab.onkeydown = (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    const next = tabs[(i + step + tabs.length) % tabs.length];
    next.focus();
    show(next);
  };
});

/* The contents of the guide follow along */
const topics = [...document.querySelectorAll(".topics section")];
if (topics.length) {
  const links = new Map([...document.querySelectorAll(".contents a")].map((a) => [a.hash.slice(1), a]));
  const mark = () => {
    const end = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
    const now = end ? topics.at(-1) : topics.findLast((t) => t.getBoundingClientRect().top < innerHeight * .3) || topics[0];
    for (const [id, a] of links) id === now.id ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current");
  };
  addEventListener("scroll", mark, { passive: true });
  mark();
}

/* Crossing from one screen to the other. The light has the shape, colours and timing of sidestep/light.py. */
if ($("crossing")) {
  const COLOURS = { mac: ["#ffc79f", "#f07a48", "#c98a86", "#5d8fb8"], pc: ["#c4e8ff", "#3fb0cf", "#1f8f9c", "#7fa9d8"] };
  const DEPTH = 190, SECONDS = 1.7, CURVE = [.25, .1, .25, 1];
  const strength = (t) => (t < .12 ? t / .12 * (2 - t / .12) : t < .4 ? 1 : (1 - (t - .4) / .6) ** 1.5);
  const ease = (t) => {
    const at = (a, b, u) => 3 * (1 - u) ** 2 * u * a + 3 * (1 - u) * u * u * b + u ** 3;
    let low = 0, high = 1;
    for (let i = 0; i < 18; i++) { const m = (low + high) / 2; if (at(CURVE[0], CURVE[2], m) < t) low = m; else high = m; }
    return at(CURVE[1], CURVE[3], low);
  };

  /** Each side the light passes: [edge, first, last, how far it has come by then]. */
  function pieces(w, h, edge, at) {
    const sides = [["up", 0, w], ["right", 0, h], ["down", w, 0], ["left", h, 0]], start = sides.findIndex((s) => s[0] === edge), found = [];
    for (const step of [1, -1]) {
      let left = w + h, passed = 0, i = start, first = at;
      while (left > 0) {
        const [name, a, b] = sides[(i + 8) % 4], goal = step > 0 ? b : a, length = Math.min(left, Math.abs(goal - first));
        if (length > 0) found.push([name, first, first + (goal > first ? length : -length), passed]);
        left -= length; passed += length; i += step;
        const next = sides[(i + 8) % 4];
        first = step > 0 ? next[1] : next[2];
      }
    }
    return found;
  }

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

  const lights = { pc: [], mac: [] };
  let running = false;
  function shine(id, edge, at, look, arriving) {
    const canvas = $(id).querySelector("canvas"), ratio = Math.min(2, devicePixelRatio);
    const w = Math.round(canvas.clientWidth * ratio), h = Math.round(canvas.clientHeight * ratio);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    // These screens are small, so the light reaches a little deeper than to scale.
    const scale = Math.max(w / 1500, .34 * ratio), half = w + h, tail = half * (arriving ? .55 : .3), head = half * .06 + 40 * scale;
    lights[id] = lights[id].slice(-2);
    lights[id].push({ start: performance.now(), far: arriving ? half : half * .13, tail, image: strip(COLOURS[look], tail, head, DEPTH * scale, scale), sides: pieces(w, h, edge, Math.min(.99, Math.max(.01, at)) * h) });
    if (!running) { running = true; requestAnimationFrame(frame); }
  }
  function frame(time) {
    running = false;
    for (const id of ["pc", "mac"]) {
      const canvas = $(id).querySelector("canvas"), g = canvas.getContext("2d"), { width: w, height: h } = canvas;
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.clearRect(0, 0, w, h);
      lights[id] = lights[id].filter((l) => time - l.start < SECONDS * 1000);
      for (const l of lights[id]) {
        running = true;
        const t = Math.max(0, (time - l.start) / 1000 / SECONDS), gone = l.far * ease(t);
        g.globalAlpha = strength(t);
        for (const [edge, first, last, passed] of l.sides) {
          // Lay the side along the top, with the light going right.
          const way = last > first ? 1 : -1;
          g.save();
          if (edge === "up") g.setTransform(way, 0, 0, 1, first, 0);
          if (edge === "down") g.setTransform(way, 0, 0, -1, first, h);
          if (edge === "left") g.setTransform(0, way, 1, 0, 0, first);
          if (edge === "right") g.setTransform(0, way, -1, 0, w, first);
          g.beginPath(); g.rect(0, 0, Math.abs(last - first), l.image.height); g.clip();
          g.drawImage(l.image, gone - passed - l.tail, 0);
          g.restore();
        }
      }
    }
    if (running) requestAnimationFrame(frame);
  }

  let on = null;
  function arrive(id, at = .5) {
    if (on === id) return;
    const was = on;
    on = id;
    for (const each of ["pc", "mac"]) $(each).querySelector("span").textContent = each === id ? "The cursor is here" : "";
    reveal([$(id).querySelector("span")], 10);
    if (!was || still) return;
    shine(was, id === "mac" ? "right" : "left", at, id, false);
    shine(id, id === "mac" ? "left" : "right", at, id, true);
  }

  /* It shows itself a few times, until the visitor's own mouse takes over. */
  const arrow = $("arrow"), desk = $("crossing");
  let own = false, moving;
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  /** A place on a screen, from 0 to 1 each way, in the desk's own pixels. */
  function place(id, x, y) {
    const d = desk.getBoundingClientRect(), s = $(id).getBoundingClientRect();
    return `${s.x - d.x + s.width * x}px ${s.y - d.y + s.height * y}px`;
  }
  async function glide(id, from, to, easing) {
    if (own) return;
    moving = arrow.animate([{ translate: place(id, ...from) }, { translate: place(id, ...to) }], { duration: 850, easing, fill: "forwards" });
    await moving.finished.catch(() => {});
  }
  async function demonstrate() {
    arrive("pc");
    if (still) return;
    await wait(900);
    arrow.toggleAttribute("hidden", own);
    for (let round = 0; round < 3 && !own; round++) {
      await glide("pc", [.62, .74], [.97, .6], "cubic-bezier(.5, 0, .9, .7)");
      if (own) break;
      arrive("mac", .6);
      await glide("mac", [.02, .6], [.6, .72], "cubic-bezier(.1, .4, .3, 1)");
      await wait(2300);
      if (own || round === 2) break;
      await glide("mac", [.6, .72], [.02, .6], "cubic-bezier(.5, 0, .9, .7)");
      if (own) break;
      arrive("pc", .6);
      await glide("pc", [.97, .6], [.62, .74], "cubic-bezier(.1, .4, .3, 1)");
      await wait(1900);
    }
  }
  for (const id of ["pc", "mac"]) {
    const take = (e) => {
      own = true;
      arrow.toggleAttribute("hidden", true);
      const r = $(id).getBoundingClientRect();
      arrive(id, (e.clientY - r.y) / r.height);
    };
    $(id).addEventListener("pointerenter", (e) => e.pointerType !== "touch" && take(e));
    $(id).addEventListener("click", take);
  }
  demonstrate();
}
