"use strict";
/* The small panel that opens from the menu bar or the taskbar. */

let shown = "";
const tiles = new Map();

function tile(c) {
  let node = tiles.get(c.id);
  if (!node) {
    node = el("button", {}, el("span", { className: "label" }, el("b"), el("span")));
    tiles.set(c.id, node);
  }
  const active = desk ? hasCursor(c) : false;
  node.className = `tile aura ${c.lit ? c.look : "offline"}${active ? " has-cursor" : ""}`;
  node.disabled = !desk?.online || !c.lit;
  node.title = active ? `The cursor is on ${c.name}` : `Move the cursor to ${c.name}`;
  node.setAttribute("aria-pressed", active);
  node.onclick = () => active || run("switch", { id: c.main ? null : c.id });
  const [name, about] = node.firstChild.children;
  name.textContent = c.name;
  about.textContent = !c.lit ? "Offline" : c.battery ? `${c.battery.percent}% ${c.battery.charging ? "and charging" : "battery"}` : c.here ? "This computer" : "Connected";
  return node;
}

function renderRoute(name, title) {
  const view = state.sound, route = view[name], find = (id) => view.computers.find((c) => c.id === id);
  const [from, to] = [find(route.from), find(route.to)];
  $(name + "-name").textContent = title(from.name);
  $(name + "-note").textContent = { off: `On ${to.name}`, starting: "Connecting", live: `Live on ${to.name}`, waiting: "Starts once both are connected" }[route.status]
    || "Open Sidestep to finish setting this up";
  $(name + "-on").checked = route.on;
}

function render() {
  applyTheme();
  const all = state.role ? computers() : [], others = peers().filter((p) => p.online);
  const nodes = all.length > 1 ? all.map(tile) : [];
  if (nodes.length !== $("quick-computers").children.length || nodes.some((n, i) => n !== $("quick-computers").children[i])) {
    $("quick-computers").replaceChildren(...nodes);
  }
  $("quick-none").hidden = all.length > 1;
  $("quick-none").textContent = "Open Sidestep to connect your first computer.";
  const scenes = desk?.scenes || [];
  $("quick-scenes").hidden = all.length < 2 || !scenes.length;
  $("quick-scenes").replaceChildren(...scenes.map((s) => {
    const on = s.id === desk.scene;
    return el("button", { id: "scene-" + s.id, className: on ? "dark" : "white", disabled: !desk.online, title: on ? `Turn off ${s.name}` : `Turn on ${s.name}`,
      ariaPressed: on, onclick: () => run("use_scene", { id: on ? null : s.id }) }, el("span", { textContent: s.name }));
  }));
  const routes = state.sound?.computers.length > 1;
  $("quick-routes").hidden = !routes;
  if (routes) {
    renderRoute("sound", (name) => `Hear ${name}`);
    renderRoute("mic", (name) => `Use the ${name} microphone`);
  }
  // With several computers the window is the place to choose one.
  $("quick-send").disabled = !others.length;
  $("quick-send").onclick = () => (others.length === 1 ? sendTo(others[0].id) : show());
  const seen = all.filter((c) => !c.here && c.online);
  $("quick-see").disabled = !desk?.online || !seen.length;
  $("quick-see").onclick = () => (seen.length === 1 ? seeScreen(seen[0].id) : show());
  $("quick-lock").disabled = !desk?.online;
  $("quick-lock").textContent = desk?.locked ? "Unlock cursor" : "Lock cursor";
  $("quick-lock").onclick = () => run("set_locked", { locked: !desk.locked });
  $("quick-actions").hidden = all.length < 2;
  const moving = state.transfers.find((t) => t.status === "active");
  $("quick-moving").hidden = !moving;
  if (moving) {
    $("quick-moving").textContent = `${moving.incoming ? "Receiving" : "Sending"} ${moving.name}, ${Math.floor(moving.moved / Math.max(1, moving.size) * 100)}%`;
  }
  measure();
}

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
for (const name of ["sound", "mic"]) {
  $(name + "-on").onchange = (e) => run("set_sound", { name, changes: { on: e.target.checked } });
}
addEventListener("keydown", (e) => e.key === "Escape" && post("panel?close").catch(() => {}));
addEventListener("contextmenu", (e) => e.preventDefault());
document.fonts.ready.then(() => state && measure(true));
refresh();
setInterval(refresh, 500);
document.addEventListener("visibilitychange", refresh);
