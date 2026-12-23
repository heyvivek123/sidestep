"use strict";

const $ = (id) => document.getElementById(id);
const OS = { windows: "Windows", macos: "macOS", linux: "Linux" };
let state = null;
let shown = "";
let selected = null;
let dragging = false;
let toastTimer;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c != null));
  return node;
}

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
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 6000);
}

function confirmAction(title, text, action, then) {
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-yes").textContent = action;
  $("confirm-yes").onclick = () => { $("confirm").close(); then(); };
  $("confirm").showModal();
}

async function refresh() {
  try {
    state = await request("state");
  } catch (e) {
    $("summary").textContent = e.message;
    return;
  }
  const next = JSON.stringify(state);
  if (next === shown || dragging) return;
  shown = next;
  render();
}

function render() {
  // Lists are rebuilt on change, so put keyboard focus back where it was.
  const focus = document.activeElement?.id;
  const problem = state.error || state.problem;
  $("problem-text").textContent = problem || "";
  $("fix-problem").hidden = Boolean(state.error) || !state.fixable;
  $("problem").hidden = !problem;
  $("choose").hidden = Boolean(state.role);
  $("host").hidden = state.role !== "host";
  $("guest").hidden = state.role !== "guest";
  $("open-settings").hidden = !state.role;
  $("summary").textContent = summary();
  renderTransfers();
  if (state.role === "host") renderHost();
  if (state.role === "guest") renderGuest();
  if (focus && document.activeElement?.id !== focus) $(focus)?.focus();
}

function summary() {
  if (state.role === "host") {
    const active = state.devices.find((d) => d.id === state.active);
    if (active) return `Controlling ${active.name}. Press Ctrl+Alt+Esc to come back.`;
    const online = state.devices.filter((d) => d.online).length;
    return online ? `${online} connected` : "No other computers connected";
  }
  if (state.role === "guest") {
    if (state.controlled) return "Being controlled now";
    return state.hosts.some((h) => h.online) ? "Connected and ready" : "Not connected";
  }
  return "";
}

/* Files */

let pickFor = null;

function chooseFiles(id) {
  pickFor = id;
  $("picker").value = "";
  $("picker").click();
}

async function sendFiles(id, files) {
  for (const file of files) {
    const query = new URLSearchParams({ to: id, name: file.name });
    try {
      await request("send?" + query, { method: "POST", body: file });
    } catch (e) {
      // A send that fails midway also shows in the transfer list with its reason.
      if (!state.transfers.some((t) => t.name === file.name && t.status === "failed")) toast(e.message);
    }
  }
  refresh();
}

/** Let files be dropped on node to send them to computer id. */
function acceptFiles(node, id) {
  node.ondragover = (e) => { e.preventDefault(); node.classList.add("drop"); };
  node.ondragleave = () => node.classList.remove("drop");
  node.ondrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    node.classList.remove("drop");
    const items = [...e.dataTransfer.items].filter((item) => item.kind === "file");
    if (items.some((item) => item.webkitGetAsEntry?.()?.isDirectory)) {
      toast("Folders cannot be sent. Compress the folder first, then send the zip file.");
      return;
    }
    sendFiles(id, [...e.dataTransfer.files]);
  };
}

function fileSize(bytes) {
  const units = ["bytes", "KB", "MB", "GB", "TB"];
  let n = 0;
  while (bytes >= 1000 && n < units.length - 1) { bytes /= 1000; n++; }
  return `${n && bytes < 10 ? bytes.toFixed(1) : Math.round(bytes)} ${units[n]}`;
}

function renderTransfers() {
  const list = state.role ? state.transfers : [];
  $("transfers").hidden = !list.length;
  $("transfer-list").replaceChildren(...list.map((t) => {
    const verb = { active: t.incoming ? "Receiving from" : "Sending to", done: t.incoming ? "Received from" : "Sent to",
      failed: t.incoming ? "Not received from" : "Not sent to" }[t.status];
    const detail = t.status === "failed" ? t.error : t.status === "active"
      ? `${fileSize(t.moved)} of ${fileSize(t.size)}`
      : fileSize(t.size) + (t.incoming ? ", in Downloads" : "");
    return el("li", {},
      el("div", {}, t.name, el("span", { textContent: `${verb} ${t.peer}. ${detail}` }),
        t.status === "active" ? el("progress", { max: t.size || 1, value: t.moved, ariaLabel: t.name }) : null),
      t.incoming && t.status === "done"
        ? el("button", { id: "reveal-" + t.id, className: "quiet", textContent: "Show file", onclick: () => run("reveal", { id: t.id }) })
        : null);
  }));
}

/* Host */

function grid() {
  const reach = (axis, least) =>
    Math.min(3, Math.max(least, ...state.devices.map((d) => Math.abs(d[axis]) + 1)));
  return { cols: reach("x", 2), rows: reach("y", 1) };
}

function place(node, x, y, { cols, rows }) {
  node.style.gridColumn = x + cols + 1;
  node.style.gridRow = y + rows + 1;
  return node;
}

function where(d) {
  const parts = [];
  if (d.y) parts.push(d.y < 0 ? "above" : "below");
  if (d.x) parts.push(d.x < 0 ? "left" : "right");
  return parts.join(" and ");
}

function renderHost() {
  const { devices } = state;
  if (!devices.some((d) => d.id === selected)) selected = devices[0]?.id ?? null;
  const size = grid();
  const desk = $("desk");
  desk.style.gridTemplateColumns = `repeat(${size.cols * 2 + 1}, minmax(0, 1fr))`;

  const nodes = [];
  for (let y = -size.rows; y <= size.rows; y++) {
    for (let x = -size.cols; x <= size.cols; x++) {
      if (!x && !y) continue;
      const spot = place(el("div", { className: "spot" }), x, y, size);
      spot.dataset.x = x;
      spot.dataset.y = y;
      nodes.push(spot);
    }
  }
  nodes.push(place(
    el("div", { className: "screen" + (state.active ? "" : " active") },
      el("b", { textContent: state.name }), el("span", { textContent: "This computer" })),
    0, 0, size));
  for (const d of devices) nodes.push(place(deviceTile(d), d.x, d.y, size));
  desk.replaceChildren(...nodes);

  $("desk-hint").textContent = devices.length
    ? "Drag each computer to where it sits on your desk. With the keyboard, select one and press the arrow keys."
    : "Add your first computer and it will appear here, next to this one.";
  $("lock").setAttribute("aria-pressed", state.locked);
  $("lock").textContent = state.locked ? "Unlock cursor" : "Lock cursor here";
  $("lock").hidden = !devices.length;
  renderPanel(devices.find((d) => d.id === selected));

  if (state.code) {
    $("pairing-code").textContent = state.code.slice(0, 3) + " " + state.code.slice(3);
    $("pairing-address").textContent = state.address || "Connect this computer to your network first.";
    if (!$("pairing").open) $("pairing").showModal();
  } else if ($("pairing").open) {
    $("pairing").close();
  }
}

function deviceTile(d) {
  const status = d.id === state.active ? "In control" : d.online ? "Connected" : "Offline";
  const tile = el("button", { id: "tile-" + d.id, className: "screen", title: d.name },
    el("b", { textContent: d.name }), el("span", { textContent: status }));
  tile.classList.toggle("offline", !d.online);
  tile.classList.toggle("selected", d.id === selected);
  tile.classList.toggle("active", d.id === state.active);
  tile.setAttribute("aria-label", `${d.name}, ${status}, ${where(d)}`);
  tile.setAttribute("aria-pressed", d.id === selected);
  tile.onclick = () => { selected = d.id; render(); };
  tile.onkeydown = (e) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!step) return;
    e.preventDefault();
    let [x, y] = [d.x + step[0], d.y + step[1]];
    if (!x && !y) [x, y] = step; // hop over this computer
    if (Math.max(Math.abs(x), Math.abs(y)) <= 3) run("move_device", { id: d.id, x, y });
  };
  tile.onpointerdown = (e) => startDrag(e, d, tile);
  if (d.online) acceptFiles(tile, d.id);
  return tile;
}

function startDrag(start, d, tile) {
  if (start.button) return;
  tile.setPointerCapture(start.pointerId);
  let target = null;
  tile.onpointermove = (e) => {
    const [dx, dy] = [e.clientX - start.clientX, e.clientY - start.clientY];
    if (!dragging && Math.hypot(dx, dy) < 5) return;
    dragging = true;
    selected = d.id;
    $("desk").classList.add("dragging");
    tile.classList.add("lifted");
    tile.style.translate = `${dx}px ${dy}px`;
    target?.classList.remove("target");
    target = [...$("desk").querySelectorAll(".spot")].find((spot) => {
      const r = spot.getBoundingClientRect();
      return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    });
    target?.classList.add("target");
  };
  tile.onpointerup = tile.onpointercancel = async (e) => {
    tile.onpointermove = tile.onpointerup = tile.onpointercancel = null;
    if (!dragging) return;
    dragging = false;
    shown = "";
    $("desk").classList.remove("dragging");
    if (target && e.type === "pointerup") {
      await run("move_device", { id: d.id, x: Number(target.dataset.x), y: Number(target.dataset.y) });
    } else {
      render();
    }
  };
}

function renderPanel(d) {
  $("panel").hidden = !d;
  $("host").style.gridTemplateColumns = d ? "" : "1fr";
  if (!d) return;
  const set = (key, value) => run("set_device", { id: d.id, key, value });
  const toggle = (key, label) => el("label", { className: "switch" },
    el("input", { type: "checkbox", id: key, checked: d[key], onchange: (e) => set(key, e.target.checked) }),
    label);
  const percent = el("output", { textContent: Math.round(d.speed * 100) + "%" });
  const active = d.id === state.active;

  $("panel").replaceChildren(...[
    el("div", {},
      el("h2", { textContent: d.name }),
      el("p", { className: "hint", textContent: `${OS[d.os] || "Unknown system"}, ${d.online ? "connected" : "offline"}` })),
    d.online
      ? el("button", {
          id: "switch",
          textContent: active ? "Return to this computer" : "Switch to it now",
          onclick: () => run("switch", { id: active ? null : d.id }),
        })
      : el("p", { className: "hint", textContent: "Open Sidestep on that computer and it will reconnect by itself." }),
    d.online ? el("button", { id: "send", textContent: "Send files", onclick: () => chooseFiles(d.id) }) : null,
    d.online ? el("p", { className: "hint", textContent: "You can also drop files on its screen on your desk." }) : null,
    el("label", {}, el("span", {}, "Cursor speed ", percent),
      el("input", {
        type: "range", id: "speed", min: 0.25, max: 3, step: 0.05, value: d.speed,
        oninput: (e) => (percent.textContent = Math.round(e.target.value * 100) + "%"),
        onchange: (e) => set("speed", Number(e.target.value)),
      })),
    toggle("swap_ctrl_meta", "Swap Ctrl with Cmd or Windows key"),
    toggle("invert_scroll", "Reverse scroll direction"),
    el("button", {
      id: "forget", className: "quiet danger", textContent: "Remove computer",
      onclick: () => confirmAction(`Remove ${d.name}?`,
        "It will disconnect now. To use it again, you will need a new code.",
        `Remove ${d.name}`, () => run("forget_device", { id: d.id })),
    })].filter(Boolean));
}

/* Guest */

function renderGuest() {
  $("connected").hidden = !state.hosts.length;
  $("hosts").replaceChildren(...state.hosts.map((h) => { const row = el("li", {},
    el("div", {}, h.name,
      el("span", { textContent: h.online ? "Connected. Drop files here to send them." : h.status || "Connecting" })),
    h.online ? el("button", { id: "send-" + h.id, textContent: "Send files", onclick: () => chooseFiles(h.id) }) : null,
    el("button", {
      id: "forget-" + h.id, className: "quiet danger", textContent: "Forget computer",
      onclick: () => confirmAction(`Forget ${h.name}?`,
        "It will no longer be able to control this computer.",
        `Forget ${h.name}`, () => run("forget_host", { id: h.id })),
    }));
    if (h.online) acceptFiles(row, h.id);
    return row;
  }));
  $("pair-title").textContent = state.hosts.length ? "Connect to another computer" : "Connect to your main computer";
  $("found").hidden = !state.found.length;
  $("found-list").replaceChildren(...state.found.map((f) => el("li", {},
    el("div", {}, f.name, el("span", { textContent: f.address })),
    el("button", {
      id: "use-" + f.id, textContent: "Use this one",
      onclick: () => { $("address").value = f.address; $("code").focus(); },
    }))));
}

$("pair").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.target.querySelector("button");
  $("pair-error").textContent = "";
  button.disabled = true;
  button.textContent = "Connecting";
  try {
    await send("pair", { address: $("address").value, code: $("code").value });
    e.target.reset();
  } catch (error) {
    $("pair-error").textContent = error.message;
  }
  button.disabled = false;
  button.textContent = "Connect";
  refresh();
};
$("pair").oninput = () => ($("pair-error").textContent = "");

/* Everything else */

$("fix-problem").onclick = () => run("fix_problem");
$("clear-transfers").onclick = () => run("clear_transfers");
$("picker").onchange = (e) => sendFiles(pickFor, [...e.target.files]);
// A file dropped anywhere else must not replace the window with its contents.
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => e.preventDefault());

for (const button of document.querySelectorAll("[data-role]")) {
  button.onclick = () => run("set_role", { role: button.dataset.role });
}
$("add").onclick = () => run("start_pairing");
$("stop-pairing").onclick = () => run("cancel_pairing");
$("pairing").oncancel = () => run("cancel_pairing");
$("lock").onclick = () => run("set_locked", { locked: !state.locked });
$("confirm-no").onclick = () => $("confirm").close();

$("open-settings").onclick = () => {
  $("name").value = state.name;
  $("clipboard").checked = state.clipboard;
  $("autostart").checked = state.autostart;
  $("delay").value = state.edge_delay_ms;
  $("delay-value").textContent = state.edge_delay_ms + " ms";
  $("delay-row").hidden = $("delay-hint").hidden = state.role !== "host";
  $("settings").showModal();
};
$("close-settings").onclick = () => $("settings").close();
$("name").onchange = (e) => run("set_name", { name: e.target.value });
$("autostart").onchange = (e) => run("set_setting", { key: "autostart", value: e.target.checked });
$("clipboard").onchange = (e) => run("set_setting", { key: "clipboard", value: e.target.checked });
$("delay").oninput = (e) => ($("delay-value").textContent = e.target.value + " ms");
$("delay").onchange = (e) => run("set_setting", { key: "edge_delay_ms", value: Number(e.target.value) });
$("change-role").onclick = () => {
  const role = state.role === "host" ? "guest" : "host";
  const title = role === "host" ? "Use this computer's mouse and keyboard?" : "Control this computer from another one?";
  $("settings").close();
  confirmAction(title, "Connections in the current role will stop. Paired computers are remembered.",
    "Change role", () => run("set_role", { role }));
};
$("quit").onclick = async () => {
  $("settings").close();
  await fetch("quit", { method: "POST" }).catch(() => {});
  $("summary").textContent = "Sidestep has stopped. You can close this window.";
};

refresh();
setInterval(refresh, 500);
