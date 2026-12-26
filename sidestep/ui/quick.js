"use strict";
/* The small panel that opens from the menu bar or the taskbar. */

let shown = "";
const balls = new Map(); // of the computers and scenes, which keep moving while the rest is drawn anew

/** A ball of colour with a name below it. Its key tells computers and scenes apart. */
function ball(key, seed, look) {
  let one = balls.get(key);
  if (!one) {
    const orb = new Orb(seed), node = el("button", { onpointerdown: (e) => orb.press(e) }, orb.node, el("b"), el("span", { className: "soft" }));
    balls.set(key, one = { orb, node });
  }
  one.orb.wear(look);
  return one.node;
}

/** Put these balls there, so many in a row at most, and forget those that are gone. */
function place(box, kind, most, nodes) {
  if (nodes.length !== box.children.length || nodes.some((n, i) => n !== box.children[i])) box.replaceChildren(...nodes);
  box.style.setProperty("--in-a-row", Math.min(most, nodes.length));
  for (const [key, { orb, node }] of balls) {
    if (!key.startsWith(kind) || nodes.includes(node)) continue;
    orb.remove();
    balls.delete(key);
  }
}

function computer(c, i) {
  const node = ball("computer " + c.id, 11 + i * 20, c.lit ? c.look : "offline"), active = desk ? hasCursor(c) : false;
  const [, name, about] = node.children;
  node.classList.toggle("has-cursor", active);
  node.disabled = !desk?.online || !c.lit;
  node.title = active ? "The cursor is here" : `Move the cursor to ${c.name}`;
  node.setAttribute("aria-pressed", active);
  node.onclick = () => active || run("switch", { id: c.main ? null : c.id });
  name.textContent = c.name;
  about.textContent = !c.lit ? "Offline" : c.battery ? `${c.battery.percent}% ${c.battery.charging ? "and charging" : "battery"}`
    : active ? "Cursor is here" : c.here ? "This computer" : "Connected";
  return node;
}

function scene(s, i) {
  const on = s.id === desk.scene, node = ball("scene " + s.id, 44 + i * 9, s.look);
  node.disabled = !desk.online;
  node.title = `Turn ${on ? "off" : "on"} ${s.name}`;
  node.setAttribute("aria-pressed", on);
  node.onclick = () => run("use_scene", { id: on ? null : s.id });
  node.children[1].textContent = s.name;
  return node;
}

/** One of the round buttons. on is left out for those that do something once. */
function key(name, title, able, act, on) {
  const node = $("quick-" + name);
  node.disabled = !able;
  node.title = title;
  node.onclick = act;
  if (on !== undefined) node.setAttribute("aria-pressed", on);
}

/** Sound or microphone. Returns what there is to say about it. */
function route(name, title, say) {
  const view = state.sound, able = view?.computers.length > 1, now = able && view[name], on = Boolean(now?.on);
  const [from, to] = able ? [now.from, now.to].map((id) => view.computers.find((c) => c.id === id)?.name) : [];
  key(name, able ? say(from, to) : title, able, () => run("set_sound", { name, changes: { on: !on } }), on);
  return !on || ["starting", "live"].includes(now.status) ? "" : now.status === "waiting" ? `${title} starts once both are connected` : `${title}: open Rybbon to finish setting it up`;
}

function camera() {
  const view = desk?.online ? desk.camera : null, name = (id) => find(id)?.name;
  key("camera", view ? `Use the camera of ${name(view.from)} on ${name(view.to)}` : "Works from a Mac to a Windows PC", Boolean(view),
    () => run("set_camera", { changes: { on: !view.on } }), Boolean(view?.on));
  return view?.on && view.status === "failed" ? "Camera: open Rybbon to see what is wrong" : "";
}

/** Another computer as one more screen of this one, or the other way round if only that is possible. */
function secondScreen(all) {
  const second = desk?.online ? desk.second : null, on = Boolean(second?.id);
  const able = second ? all.filter((c) => (c.main ? second.lenders?.length : c.online && second.able)) : [];
  const others = able.filter((c) => !c.here), choice = others.length ? others : able;
  key("second", on ? `Stop using ${find(second.id)?.name} as a second screen` : choice.length === 1 ? `Use ${choice[0].name} as a second screen` : "Use a computer as a second screen",
    on || choice.length > 0, () => (on ? run("set_second_screen", { id: second.id, on: false }) : choice.length === 1 ? run("set_second_screen", { id: choice[0].id, on: true }) : show()), on);
  return second?.status === "installing" ? "Windows is asking for your permission" : "";
}

function render() {
  applyTheme();
  const all = state.role ? computers() : [], several = all.length > 1, others = peers().filter((p) => p.online);
  const scenes = several && desk?.scenes || [];
  place($("quick-computers"), "computer", 3, several ? all.map(computer) : []);
  place($("quick-scenes"), "scene", 4, scenes.map(scene));
  for (const id of ["quick-computers", "quick-keys"]) $(id).hidden = !several;
  $("quick-scenes").hidden = !scenes.length;
  $("quick-none").hidden = several;
  $("quick-none").textContent = "Open Rybbon to connect your first computer.";

  const news = [
    route("sound", "Sound", (from, to) => `Hear ${from} on ${to}`),
    route("mic", "Microphone", (from, to) => `Use the microphone of ${from} on ${to}`),
    camera(), secondScreen(all)];
  const volume = $("quick-volume"), sound = state.sound?.computers.length > 1 ? state.sound.sound : null;
  volume.disabled = !sound?.on; // it keeps its place, so that nothing moves from under the mouse
  if (document.activeElement !== volume || !sound) volume.value = sound ? sound.volume : 1;
  fill();
  // With several computers the window is the place to choose one.
  key("send", "Send files to another computer", others.length > 0, () => (others.length === 1 ? sendTo(others[0].id) : show()));
  const seen = all.filter((c) => !c.here && c.online);
  key("see", "See the screen of another computer", Boolean(desk?.online && seen.length), () => (seen.length === 1 ? seeScreen(seen[0].id) : show()));
  key("lock", desk?.locked ? "Let the cursor cross again" : "Keep the cursor where it is", Boolean(desk?.online), () => run("set_locked", { locked: !desk.locked }), Boolean(desk?.locked));
  key("low", "No animations, edge light or live graphs", true, () => run("set_power", { changes: { on: !state.power.low } }), lowPower());

  const moving = state.transfers.find((t) => t.status === "active");
  if (moving) news.unshift(`${moving.paused ? "Paused:" : moving.incoming ? "Receiving" : "Sending"} ${moving.name}, ${Math.floor(moving.moved / Math.max(1, moving.size) * 100)}%`);
  $("quick-note").textContent = news.find(Boolean) || "";
  $("quick-note").hidden = !$("quick-note").textContent;
  measure();
}

const fill = () => $("quick-volume").style.setProperty("--fill", $("quick-volume").value * 100 + "%");

let height = 0;

/** The panel is as tall as what it shows. It appears once this is known. */
function measure(again) {
  const now = Math.ceil($("quick").getBoundingClientRect().height);
  if (now === height && !again) return;
  height = now;
  post("panel?height=" + now).catch(() => {});
}

const post = (path) => request(path, { method: "POST" });
const show = () => post("show").catch((e) => toast(e.message));
const sendTo = (id) => post("files?" + new URLSearchParams({ to: id })).catch((e) => toast(e.message));

async function refresh() {
  if (document.hidden && shown) return; // it is not on screen before it has said how tall it is
  try {
    await fetchState();
  } catch (e) {
    return toast(e.message);
  }
  const next = JSON.stringify(state, (key, value) => (key === "delays" || key === "copied" ? 0 : value));
  if (next === shown) return;
  shown = next;
  render();
}

$("open").onclick = show;
$("quick-volume").oninput = fill;
$("quick-volume").onchange = (e) => {
  e.target.blur(); // so that it follows a change made elsewhere
  run("set_sound", { name: "sound", changes: { volume: Number(e.target.value) } });
};
addEventListener("keydown", (e) => {
  if (e.key === "Escape") post("panel?close").catch(() => {});
  if (e.key.toLowerCase() === "q" && e.ctrlKey && !e.altKey && !e.shiftKey) post("quit").catch(() => {}); // on a Mac, panel.py sees to Cmd+Q
});
addEventListener("contextmenu", (e) => e.preventDefault());
document.fonts.ready.then(() => state && measure(true));
refresh();
keepRefreshing();
document.addEventListener("visibilitychange", refresh);
