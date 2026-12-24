"use strict";

const $ = (id) => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)");

/** As in the app: what arrives comes in from the right, one by one, out of a soft blur. */
function reveal(nodes, distance = 28, delay = 0) {
  if (still.matches) return;
  [...nodes].forEach((node, i) => node.animate(
    [{ translate: `${distance}px 0px`, filter: "blur(6px)", opacity: 0 }, { translate: "0px 0px", filter: "blur(0px)", opacity: 1 }],
    { duration: 700, delay: delay + i * 90, easing: "cubic-bezier(.22, 1, .36, 1)", fill: "backwards" }));
}
reveal(document.querySelectorAll("[data-in]"));

/* Light or dark. The app on the front page and the computers above it follow. */
const isDark = () => document.documentElement.dataset.theme === "dark";
function dress() {
  $("theme").setAttribute("aria-pressed", isDark());
  document.querySelector("meta[name=theme-color]").content = isDark() ? "#111215" : "#eceef0";
  for (const picture of document.querySelectorAll("[data-dark]")) {
    const from = picture.localName === "source" ? "srcset" : "src";
    picture.dataset.light ||= picture.getAttribute(from);
    picture.setAttribute(from, isDark() ? picture.dataset.dark : picture.dataset.light);
  }
  dispatchEvent(new Event("look"));
}
function wear(look) {
  const change = () => { document.documentElement.dataset.theme = look; dress(); };
  if (document.startViewTransition && !still.matches) document.startViewTransition(change); else change();
}
$("theme").onclick = () => {
  const look = isDark() ? "light" : "dark";
  try { localStorage.look = look; } catch { /* then only until the page is closed */ }
  wear(look);
};
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
  try { if (localStorage.look) return; } catch { /* nothing was kept */ }
  wear(e.matches ? "dark" : "light");
});
dress();

/* The system of the visitor. A phone cannot run Sidestep, so it keeps the plain button. */
const system = navigator.maxTouchPoints > 1 && !/Windows/.test(navigator.userAgent) || /iPhone/.test(navigator.userAgent) ? null : /Mac/.test(navigator.userAgent) ? "Mac" : /Windows/.test(navigator.userAgent) ? "Windows" : null;
if (system) {
  for (const link of document.querySelectorAll("[data-download]")) link.textContent = `Download for ${system}`;
  const first = document.querySelector(`.system[data-system="${system}"]`);
  if (first) first.parentNode.prepend(first);
} else if ($("elsewhere") && navigator.maxTouchPoints > 1) {
  // On a phone or tablet the files are of no use, but a link to this page is.
  const url = location.href.split("#")[0];
  $("elsewhere").hidden = false;
  if (!navigator.share) $("share").textContent = "Copy the link";
  $("share").onclick = async () => {
    try {
      if (navigator.share) return await navigator.share({ title: document.title, url });
      await navigator.clipboard.writeText(url);
      $("share").textContent = "Copied";
      setTimeout(() => ($("share").textContent = "Copy the link"), 2500);
    } catch (e) {
      if (e.name !== "AbortError") $("share").textContent = "Copy it from the address bar";
    }
  };
}

/* Which version the download is */
if ($("version")) {
  fetch("https://api.github.com/repos/heyvivek123/sidestep/releases/latest").then((r) => (r.ok ? r.json() : Promise.reject())).then((release) => {
    const day = new Date(release.published_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
    $("version").textContent = `Version ${release.tag_name.replace("v", "")}, ${day}. `;
  }).catch(() => {}); // the page reads well without it
}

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

/* The empty background answers the mouse: small dots grow around it and settle again behind it, teal on the side of the PC and
   orange on the side of the Mac. They keep clear of the words, and nothing is drawn while the mouse rests. */
const STEP = 24, REACH = 170;
const WORDS = "h1, h2, h3, p, li, dt, dd, a, button, summary, pre, .name";
const COVERED = `${WORDS}, img, iframe, input, .card, .aura, .body, .window`;

class Dots {
  warm = new Map(); // how far each dot has grown, by its place on the page
  mouse = null;
  strength = 0;
  running = false;

  constructor() {
    const canvas = this.canvas = document.createElement("canvas");
    canvas.className = "dots-behind";
    canvas.setAttribute("aria-hidden", "true");
    document.body.prepend(canvas);
    this.g = canvas.getContext("2d");
    const move = (e) => {
      if (e.pointerType !== "mouse") return;
      this.mouse = [e.clientX, e.clientY];
      if (!this.strength) this.at = [...this.mouse];
      this.wake();
    };
    addEventListener("pointermove", move, { passive: true });
    addEventListener("pointerover", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => { this.mouse = null; this.wake(); });
    addEventListener("scroll", () => this.mouse && this.wake(), { passive: true });
    addEventListener("resize", () => { this.size(); this.wake(); });
    still.addEventListener("change", () => this.wake());
    this.size();
  }

  size() {
    const scale = this.scale = Math.min(devicePixelRatio, 2);
    this.canvas.width = innerWidth * scale; this.canvas.height = innerHeight * scale;
    const line = this.g.createLinearGradient(0, 0, innerWidth, 0);
    ["#3f8c9e", "#4b95ac", "#7f9dc4", "#e08a62", "#e2713f"].forEach((colour, i) => line.addColorStop([.05, .35, .5, .65, .95][i], colour));
    this.colours = line;
  }

  wake() {
    if (this.running) return;
    this.running = true;
    this.last = performance.now();
    requestAnimationFrame((time) => this.frame(time));
  }

  frame(time) {
    const { g, warm, scale } = this, past = Math.min(50, Math.max(1, time - this.last)), w = innerWidth, h = innerHeight, top = scrollY;
    this.last = time;
    g.setTransform(scale, 0, 0, scale, 0, 0);
    g.clearRect(0, 0, w, h);
    if (still.matches) { warm.clear(); this.strength = 0; this.running = false; return; }

    const under = this.mouse && document.elementFromPoint(...this.mouse), free = under && !under.closest(COVERED) ? 1 : 0;
    let busy = Math.abs(free - this.strength) > .004;
    this.strength = busy ? this.strength + (free - this.strength) * (1 - Math.exp(-past / 140)) : free;
    if (this.mouse) {
      const glide = 1 - Math.exp(-past / 90);
      this.at = this.at.map((v, i) => { const d = this.mouse[i] - v; if (Math.abs(d) > .3) busy = true; return v + d * glide; });
    }

    if (this.strength) {
      const [x, y] = this.at, near = [];
      for (const node of document.querySelectorAll(WORDS)) {
        const r = node.getBoundingClientRect();
        if (r.width && r.right > x - REACH - 20 && r.left < x + REACH + 20 && r.bottom > y - REACH - 20 && r.top < y + REACH + 20) near.push(r);
      }
      for (let i = Math.ceil((x - REACH) / STEP); i * STEP < x + REACH; i++) {
        for (let j = Math.ceil((y + top - REACH) / STEP); j * STEP < y + top + REACH; j++) {
          const px = i * STEP, py = j * STEP - top, far = Math.hypot(px - x, py - y) / REACH;
          if (far >= 1) continue;
          let goal = (1 - far * far) ** 2 * this.strength;
          for (const r of near) {
            const gap = Math.hypot(Math.max(r.left - px, 0, px - r.right), Math.max(r.top - py, 0, py - r.bottom));
            goal *= Math.min(1, Math.max(0, (gap - 4) / 20));
          }
          const key = `${i} ${j}`, now = warm.get(key)?.[0] || 0;
          if (goal > now) warm.set(key, [now + (goal - now) * (1 - Math.exp(-past / 80)), goal]);
          else if (warm.has(key)) warm.get(key)[1] = goal;
        }
      }
    }

    g.fillStyle = this.colours;
    for (const [key, dot] of warm) {
      if (dot[0] > dot[1]) dot[0] = dot[1] + (dot[0] - dot[1]) * Math.exp(-past / 420); // back again, more slowly
      if (Math.abs(dot[0] - dot[1]) > .004) busy = true;
      if (dot[0] < .01 && dot[1] < .01) { warm.delete(key); continue; }
      const [i, j] = key.split(" ");
      g.globalAlpha = Math.min(1, dot[0] * 1.15);
      g.beginPath();
      g.arc(i * STEP, j * STEP - top, .7 + 3.1 * dot[0], 0, 7);
      g.fill();
      dot[1] = 0; // unless the mouse is still near in the next frame
    }
    g.globalAlpha = 1;
    if (busy) requestAnimationFrame((next) => this.frame(next)); else this.running = false;
  }
}
if (matchMedia("(hover: hover) and (pointer: fine)").matches) new Dots();
