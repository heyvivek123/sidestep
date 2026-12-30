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
  document.querySelector("meta[name=theme-color]").content = isDark() ? "#131313" : "#eceef0";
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
// While the one look fades into the other, the browser gives every press to the page and none to the button.
addEventListener("click", (e) => {
  const { left, right, top, bottom } = $("theme").getBoundingClientRect();
  if (isOpen() && e.target === document.documentElement && e.clientX >= left && e.clientX <= right && e.clientY >= top && e.clientY <= bottom) $("theme").click();
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
  try { if (localStorage.look) return; } catch { /* nothing was kept */ }
  wear(e.matches ? "dark" : "light");
});
dress();

/* The menu at the top, one shape that grows. */
const isOpen = () => document.documentElement.classList.contains("menu-open");
function openMenu(yes) {
  document.documentElement.classList.toggle("menu-open", yes);
  $("menu").setAttribute("aria-expanded", yes);
  from = scrollY;
}
$("menu").onclick = () => openMenu(!isOpen());
$("veil").onclick = () => openMenu(false);
$("bar").addEventListener("click", (e) => { if (e.target.closest("a")) openMenu(false); });
$("bar").addEventListener("focusout", (e) => { if (e.relatedTarget && !$("bar").contains(e.relatedTarget)) openMenu(false); });
addEventListener("keydown", (e) => { if (e.key === "Escape" && isOpen()) { openMenu(false); $("menu").focus(); } });
let from = 0; // who scrolls on is done with the menu
addEventListener("scroll", () => { if (isOpen() && Math.abs(scrollY - from) > 60) openMenu(false); }, { passive: true });
document.querySelectorAll("#panel li, #panel .foot").forEach((node, i) => node.style.setProperty("--i", i));
for (const tile of document.querySelectorAll(".tile")) tile.addEventListener("pointerenter", (e) => {
  const { left, top, width, height } = tile.getBoundingClientRect(), x = (e.clientX - left) / width, y = (e.clientY - top) / height;
  tile.style.setProperty("--x", `${Math.min(1, Math.max(0, x)) * 100}%`);
  tile.style.setProperty("--y", y < .5 ? "0%" : "100%");
});
{ // A dot goes to the link one points at, as the arrow does from one computer to the other. On its own page it waits at that one.
  const list = document.querySelector("#panel ul"), dot = el("li", { className: "at", ariaHidden: "true" }), now = list.querySelector("[aria-current]");
  list.append(dot);
  const to = (link) => {
    if (!link) return dot.classList.remove("on");
    const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = link.parentNode;
    if (!dot.classList.contains("on")) dot.style.transition = "none"; // it appears there, and only then travels
    dot.style.translate = `${offsetLeft + offsetWidth - 6}px ${offsetTop + offsetHeight / 2}px`;
    dot.offsetWidth;
    dot.style.transition = "";
    dot.classList.add("on");
  };
  for (const link of list.querySelectorAll("a")) for (const kind of ["mouseenter", "focus"]) link.addEventListener(kind, () => to(link));
  list.addEventListener("mouseleave", () => to(now));
  $("menu").addEventListener("click", () => to(now));
}

/* The system of the visitor. A phone cannot run Rybbon, so it keeps the plain button. */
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

/* Which version the download is. Its files are called Rybbon from 0.14 on. */
const files = document.querySelectorAll('a[href*="/latest/download/"]');
if (files.length) {
  fetch("https://api.github.com/repos/heyvivek123/sidestep/releases/latest").then((r) => (r.ok ? r.json() : Promise.reject())).then((release) => {
    const day = new Date(release.published_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
    if ($("version")) $("version").textContent = `Version ${release.tag_name.replace("v", "")}, ${day}. `;
    for (const link of files) {
      const file = release.assets.find((a) => a.name === link.href.split("/").at(-1).replace("Sidestep", "Rybbon"));
      if (file) link.href = file.browser_download_url;
    }
  }).catch(() => {}); // the page reads well without it
  for (const link of files) link.addEventListener("click", () => window.umami?.track("Download", { system: link.href.includes("Mac") ? "Mac" : "Windows" }));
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

/* A ribbon follows the arrow, in a colour of its own after every reload. */
const RIBBONS = [ // light end, middle, dark end
  ["#a5d873", "#5cba49", "#1f8f35"], ["#ffc08a", "#f58a62", "#e4504a"], ["#ffe27a", "#fbc63f", "#ee9f1c"], ["#9fd0f5", "#4b9fe6", "#1f6fcb"],
  ["#a3dcd6", "#3fa9a5", "#1b6f78"], ["#ffc2d6", "#f584ab", "#dd4f86"],
  ["#86cf8e", "#45b3d8", "#2f7fd0"], ["#ffb27a", "#f0583a", "#b0608c"], ["#d3d6da", "#8f9398", "#63666b"], ["#ff9cec", "#b07cf4", "#6f7cf4"],
  ["#cbc2ff", "#e8523f", "#a8382f"], ["#ffd26c", "#5fc07a", "#35b596"], ["#9ccf5c", "#ffb63f", "#ff7f24"], ["#a8d8c2", "#49a37e", "#2f7d62"],
  null, // no colour: black on the light page, white on the dark one, as the arrow
];
const LIFE = 260, WIDTH = 7; // milliseconds a piece of it stays, pixels at the arrow
const ribbon = (() => {
  let last = -1;
  try { last = Number(localStorage.ribbon ?? -1); } catch { /* then the same one may come twice */ }
  const others = RIBBONS.map((_, i) => i).filter((i) => i !== last);
  const mine = others[Math.floor(Math.random() * others.length)];
  try { localStorage.ribbon = mine; } catch { /* as above */ }
  return mine;
})();
let points = [], pen = null, drawing = false;

function drawRibbon() {
  const now = performance.now();
  points = points.filter((p) => now - p.at < LIFE);
  drawing = points.length > 0;
  fitRibbon();
  if (!drawing) return;
  requestAnimationFrame(drawRibbon);
  // Evened out twice, so that quick turns stay round.
  let line = points;
  for (let n = 0; n < 2; n++) line = line.map((p, i) => {
    const a = line[i - 1], b = line[i + 1];
    return a && b ? { x: (a.x + 2 * p.x + b.x) / 4, y: (a.y + 2 * p.y + b.y) / 4, at: p.at } : p;
  });
  if (line.length < 3) return;
  const half = (p) => WIDTH / 2 * Math.max(0, 1 - (now - p.at) / LIFE) ** .7;
  const side = (way) => line.map((p, i) => {
    const a = line[Math.max(0, i - 1)], b = line[Math.min(line.length - 1, i + 1)], long = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    return [p.x - (b.y - a.y) / long * half(p) * way, p.y + (b.x - a.x) / long * half(p) * way];
  });
  const [light, middle, dark] = RIBBONS[ribbon] ?? (isDark() ? ["#c9ced6", "#eceef0", "#ffffff"] : ["#8b9099", "#3a3d44", "#111215"]);
  const first = line[0], end = line.at(-1), paint = pen.createLinearGradient(first.x, first.y, end.x + .01, end.y);
  paint.addColorStop(0, `${light}00`);
  paint.addColorStop(.35, light);
  paint.addColorStop(.75, middle);
  paint.addColorStop(1, dark);
  pen.fillStyle = paint;
  pen.beginPath();
  const outline = [...side(1), ...side(-1).reverse()];
  outline.forEach(([x, y], i) => {
    const [nextX, nextY] = outline[(i + 1) % outline.length];
    if (i) pen.quadraticCurveTo(x, y, (x + nextX) / 2, (y + nextY) / 2); else pen.moveTo(x, y);
  });
  pen.closePath();
  pen.fill();
  pen.beginPath();
  pen.arc(end.x, end.y, half(end), 0, 7);
  pen.fill();
}
/** An empty picture just large enough for the ribbon, where it is. It grows in steps, so that it is not made anew all the time. */
function fitRibbon() {
  const { canvas } = pen, scale = devicePixelRatio || 1;
  const [x, y] = ["x", "y"].map((way) => Math.floor(Math.min(...points.map((p) => p[way]))) - WIDTH);
  const [wide, high] = [["x", x], ["y", y]].map(([way, from]) => Math.ceil((Math.max(...points.map((p) => p[way])) + WIDTH - from) / 128) * 128);
  canvas.hidden = !drawing;
  if (!drawing) return;
  if (canvas.width !== Math.round(wide * scale) || canvas.height !== Math.round(high * scale)) {
    [canvas.width, canvas.height] = [Math.round(wide * scale), Math.round(high * scale)];
    Object.assign(canvas.style, { width: wide + "px", height: high + "px" });
  }
  canvas.style.translate = `${x}px ${y}px`;
  pen.setTransform(1, 0, 0, 1, 0, 0);
  pen.clearRect(0, 0, canvas.width, canvas.height);
  pen.setTransform(scale, 0, 0, scale, -x * scale, -y * scale);
}
addEventListener("pointermove", (e) => {
  if (e.pointerType !== "mouse" || still.matches) return;
  if (!pen) {
    const canvas = document.createElement("canvas");
    canvas.className = "ribbon";
    canvas.ariaHidden = "true";
    document.body.append(canvas);
    pen = canvas.getContext("2d");
  }
  const at = performance.now();
  // Back from the app on the page, which has a mouse of its own: a new ribbon, not one across the window.
  if (points.length && at - points.at(-1).at > 90) points = [];
  if (!drawing) requestAnimationFrame(drawRibbon);
  drawing = true;
  const moves = e.getCoalescedEvents?.() ?? [];
  for (const move of moves.length ? moves : [e]) points.push({ x: move.clientX + 7, y: move.clientY + 11, at });
}, { passive: true });

/* Balls of colour as in the app. orbs.js, which draws them, is only fetched where they are shown. */

/** What orbs.js needs from the app's own code. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/** Call seen with whether any of it is on the screen, whenever that changes. In a busy moment several changes come at once. */
const whenSeen = (node, seen, threshold = 0) => new IntersectionObserver((all) => seen(all.at(-1).isIntersecting), { threshold }).observe(node);

/** One that drifts by itself, and that a finger or the mouse pushes about. If it is calm, only a press does. */
function ball(seed, look, place, calm) {
  const orb = new Orb(seed);
  orb.wear(look, null);
  orb.node.onpointerdown = (e) => orb.press(e);
  // Once when the mouse moves onto it, but not when it only rolls by under one that stands still.
  let over = false;
  orb.node.onpointermove = (e) => { if (!calm && e.pointerType === "mouse" && !over) { over = true; orb.press(e); } };
  orb.node.onpointerleave = () => { over = false; };
  whenSeen(place || orb.node, (seen) => {
    orb.node.classList.toggle("unseen", !seen); // nothing is drawn out of sight
    if (seen) Orb.go();
  });
  return orb;
}

// Where a page has a round gradient for one of them, it takes its place. orbs.js has been read by then.
addEventListener("DOMContentLoaded", () => {
  for (const [i, plain] of document.querySelectorAll("[data-ball]").entries()) plain.replaceWith(ball(11 + 20 * i, plain.dataset.ball, null, true).node);
});
