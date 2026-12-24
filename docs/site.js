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

/* How the light where the cursor crosses comes and goes, as in sidestep/light.py. */
const SECONDS = 1.4;
const strength = (t) => (t < .12 ? t / .12 * (2 - t / .12) : t < .4 ? 1 : (1 - (t - .4) / .6) ** 1.5);

/* On the background of every page a fine glowing line follows the mouse, in the colours of the green gradient. It lies behind
   everything, narrows as it fades, and once the mouse rests nothing is drawn. */
const FINELY = { colorType: "float16" }; // fine steps between shades, in browsers that have them
class Glow {
  static STEP = 2.5; // between two spots of light
  static REACH = 22; // of the faint glow
  static CORE = 2.6; // of the bright line in its middle
  static SECONDS = 1;
  static COLOURS = ["#e5b882", "#70c254", "#30a63b", "#59ad70"]; // .green in shared.css

  spots = [];
  running = false;

  constructor() {
    const canvas = this.canvas = document.createElement("canvas");
    canvas.className = "glow";
    canvas.setAttribute("aria-hidden", "true");
    document.body.prepend(canvas);
    this.g = canvas.getContext("2d", FINELY);
    this.images = this.paint(Glow.COLOURS);
    this.size();
    addEventListener("resize", () => this.size());
    addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || still.matches) return;
      this.mouse = [e.clientX, e.clientY];
      this.at ||= [...this.mouse];
      if (!this.running) { this.running = true; this.last = performance.now(); requestAnimationFrame((time) => this.frame(time)); }
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => (this.mouse = this.at = this.end = null));
  }

  size() {
    this.scale = Math.min(devicePixelRatio, 2);
    this.canvas.width = innerWidth * this.scale; this.canvas.height = innerHeight * this.scale;
  }

  /** One spot in every shade it goes through as it fades. */
  paint(colours) {
    const parts = colours.map((c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16))), size = Glow.REACH * 4;
    return Array.from({ length: 24 }, (_, n) => {
      const place = n / 23 * 3, i = Math.min(2, Math.floor(place)), colour = parts[i].map((v, k) => Math.round(v + (parts[i + 1][k] - v) * (place - i)));
      const image = document.createElement("canvas");
      image.width = image.height = size;
      const g = image.getContext("2d", FINELY), light = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
      for (let r = 0; r <= 40; r++) {
        const far = r / 40, bright = .5 * Math.exp(-((far * Glow.REACH / Glow.CORE) ** 2)) + .085 * (1 - far * far) ** 3;
        light.addColorStop(far, `rgb(${colour.join(" ")} / ${bright})`);
      }
      g.fillStyle = light; g.fillRect(0, 0, size, size);
      return image;
    });
  }

  /** The light glides after the mouse in a curve: from the middle of the last step to the middle of this one. */
  follow(time, past) {
    const glide = 1 - Math.exp(-past / 45), before = this.at, now = this.at = before.map((v, i) => v + (this.mouse[i] - v) * glide);
    const from = this.end || before, to = this.end = before.map((v, i) => (v + now[i]) / 2);
    const far = Math.hypot(before[0] - from[0], before[1] - from[1]) + Math.hypot(to[0] - before[0], to[1] - before[1]);
    const count = Math.ceil(far / Glow.STEP);
    if (far < .5) return false;
    for (let i = 1; i <= count; i++) {
      const part = i / count, [x, y] = from.map((v, k) => (1 - part) ** 2 * v + 2 * part * (1 - part) * before[k] + part * part * to[k]);
      this.spots.push({ x, y: y + scrollY, born: time - past * (1 - part), light: Math.min(1, far / count / Glow.STEP) });
    }
    return true;
  }

  frame(time) {
    const { g, canvas } = this, moved = this.mouse && this.follow(time, Math.min(50, Math.max(1, time - this.last)));
    this.last = time;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.clearRect(0, 0, canvas.width, canvas.height);
    g.scale(this.scale, this.scale);
    this.spots = still.matches ? [] : this.spots.filter((s) => time - s.born < Glow.SECONDS * 1000);
    for (const spot of this.spots) {
      const t = Math.max(0, (time - spot.born) / 1000 / Glow.SECONDS), reach = Glow.REACH * (1 - .75 * t);
      g.globalAlpha = strength(t) * spot.light;
      g.drawImage(this.images[Math.min(23, Math.floor(t * 24))], spot.x - reach, spot.y - scrollY - reach, reach * 2, reach * 2);
    }
    if (moved || this.spots.length) requestAnimationFrame((next) => this.frame(next)); else this.running = false;
  }
}
if (matchMedia("(hover: hover) and (pointer: fine)").matches) new Glow();
