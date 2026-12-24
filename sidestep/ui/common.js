"use strict";
/* What the window and the quick panel share. Each of them has its own refresh(). */

const $ = (id) => document.getElementById(id);
let state = null;
let toastTimer;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c != null));
  return node;
}

function svg(tag, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function icon(name) {
  const node = svg("svg", { "aria-hidden": "true" });
  node.append(svg("use", { href: "#i-" + name }));
  return node;
}

const badge = (text, on) => el("span", { className: "badge" + (on ? " on" : ""), textContent: text });

/* Motion. Things that are pressed or switched spring (see app.css).
   Things that arrive are revealed: one by one, from right to left, out of a soft blur.
   Screens on the desk glide. */

const GLIDE = "cubic-bezier(.22, 1, .36, 1)"; // slows to a stop without a bounce
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const lowPower = () => Boolean(state?.power?.low);
const still = { get matches() { return calm.matches || lowPower(); } };

/** Reveal nodes one after another, each coming in from the right by this many pixels. */
function reveal(nodes, distance = 24, delay = 0) {
  if (still.matches) return;
  [...nodes].filter((node) => !node.hidden).forEach((node, i) => node.animate(
    [{ translate: `${distance}px 0px`, filter: "blur(6px)", opacity: 0 }, { translate: "0px 0px", filter: "blur(0px)", opacity: 1 }],
    { duration: 520, delay: delay + i * 60, easing: GLIDE, fill: "backwards" }));
}

/** Set text, revealing it when it changes. */
function say(node, text) {
  if (node.textContent === text) return;
  const first = !node.textContent;
  node.textContent = text;
  if (!first) reveal([node], 10);
}

/* Talking to the app */

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Sidestep has stopped. Start it again to continue.");
  }
  const body = await response.json();
  if (!response.ok) throw new Error(body.error);
  return body;
}

const send = (command, args = {}) =>
  request("do/" + command, { method: "POST", body: JSON.stringify(args) });

async function run(command, args) {
  try {
    await send(command, args);
  } catch (e) {
    toast(e.message);
  }
  await refresh();
}

function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  reveal([$("toast")]);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), Math.max(6000, message.length * 110)); // time to read it twice
}

/* The computers */

/** The computer with the mouse and keyboard and those around it, as both windows show them. Null before the first time. */
let desk = null;

/** Those that this one talks to. */
const peers = () => (state.role === "host" ? state.devices : state.hosts) || [];

/** Every computer on the desk: this one, the main one, then the rest. */
function computers() {
  const all = desk ? [{ id: desk.id, name: desk.name, look: desk.look, os: desk.os, online: desk.online, x: 0, y: 0, main: true }, ...desk.devices]
    : [{ id: state.id, name: state.name, look: state.look, os: state.os, online: true }, ...peers()];
  const own = all.findIndex((c) => c.id === state.id);
  if (own < 0) return all;
  const here = { ...all[own], name: state.name, here: true, lit: true };
  return [here, ...all.filter((c, i) => i !== own)].map((c) => ({ ...c, lit: c.lit || c.online }));
}

const find = (id) => computers().find((c) => c.id === id);
/** Whether the cursor is on this computer. */
const hasCursor = (c) => desk.online && (c.main ? !desk.active : c.id === desk.active);

async function fetchState() {
  state = await request("state");
  desk = state.role === "host" ? { ...state, online: true } : state.desk;
}

/** Open the small window that shows another computer's screen. */
async function seeScreen(id) {
  const query = "?" + new URLSearchParams({ id });
  try {
    if ((await request("watch" + query, { method: "POST" })).browser) open("peek" + query, "peek", "width=600,height=460");
  } catch (e) {
    toast(e.message);
  }
}

/**
 * Draw the screen or camera of a computer on a canvas, for ever.
 * wanted() says what to ask for, or null for nothing now. tell() hears how it goes each time.
 */
async function followPictures(canvas, wanted, tell) {
  const brush = canvas.getContext("2d");
  let now = { number: 0, status: "", cursor: "", detail: "" }, of;
  const pause = (ms) => new Promise((done) => setTimeout(done, ms));
  while (true) {
    const want = document.hidden ? null : wanted();
    if (want?.of !== of) {
      of = want?.of;
      now = { number: 0, status: "", cursor: "", detail: "" };
    }
    if (!want) { await pause(200); continue; }
    try {
      const answer = await fetch("look?" + new URLSearchParams({ after: now.number, cursor: now.cursor, status: now.status, ...want }));
      if (!answer.ok) throw new Error();
      const said = (name) => answer.headers.get("X-" + name);
      const blob = await answer.blob();
      if (blob.size) {
        const picture = await createImageBitmap(blob);
        if (canvas.width !== picture.width || canvas.height !== picture.height) [canvas.width, canvas.height] = [picture.width, picture.height];
        brush.drawImage(picture, 0, 0);
        picture.close();
        now.number = Number(said("Number"));
      }
      Object.assign(now, { cursor: said("Cursor"), status: said("Status"), detail: decodeURIComponent(said("Detail")) });
      tell(now);
    } catch {
      Object.assign(now, { status: "", detail: "" });
      tell(now);
      await pause(1000);
    }
  }
}

/** Follow the chosen appearance. */
function applyTheme() {
  const dark = state.appearance === "system"
    ? matchMedia("(prefers-color-scheme: dark)").matches : state.appearance === "dark";
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.classList.toggle("low", lowPower());
}

/** Look for news as often as is worth it, for ever. */
async function keepRefreshing() {
  while (true) {
    await new Promise((done) => setTimeout(done, lowPower() ? 2000 : 500));
    await refresh();
  }
}
