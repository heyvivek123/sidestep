"use strict";
/* Takes the place of the app behind the real window, for the website. Two made-up computers, seen from the MacBook.
   Everything stays in this page: nothing is sent anywhere, also not a file that is dropped here. */

window.demo = (() => {
  const PC = "pc", MAC = "mac", start = Date.now() / 1000;
  const ends = (from, to) => ({ on: true, from, to });
  const route = (from, to) => ({ on: false, volume: 1, keep: false, device: "", from, to, status: "off", detail: null });
  const computer = (id, name, look, os, microphones) => ({ id, name, look, os, online: true, microphones, outputs: { leaks: false, others: [], earphones: id === MAC ? ["Earphones"] : [] } });
  const mac = {
    id: MAC, name: "MacBook", os: "macos", x: 1, y: 0, look: "sunset", online: true, version: VERSION, battery: { percent: 82, charging: false },
    delays: [1.2, 1.1, 1.3, 1.2, 1.4, 1.2, 1.1, 1.2, 1.3, 1.2], speed: 1, scroll_speed: 1, swap_ctrl_meta: false, invert_scroll: false,
  };
  const s = {
    role: "guest", id: MAC, name: "MacBook", look: "sunset", os: "macos", problem: null, fixable: false, battery: mac.battery,
    power: { on: false, battery: true, below: 20, schedule: false, from: "22:00", to: "07:00", low: false, why: null, refused: false },
    address: "192.0.2.7", port: 24850, clipboard: true, share_screen: true, auto_update: true, appearance: parent.document.documentElement.dataset.theme || "light", autostart: true,
    transfers: [["Budget.xlsx", 2.1e5], ["Garden.jpg", 4.8e6], ["Music", 1.9e8, 31], ["Trip plan.pdf", 1.3e6], ["Beach.jpg", 5.6e6]].map(([name, size, files = null], i) =>
      ({ id: "e" + i, name, size, files, peer: "Windows PC", incoming: i === 1 || i === 3, moved: size, status: "done", error: null })), watched_by: [], controlled: false, found: [], cable: {},
    copied: [
      { id: 3, from: PC, at: start - 40, text: "Dinner on Saturday, table for four" },
      { id: 2, from: MAC, at: start - 300, text: "https://rybbon.app/" },
      { id: 1, from: PC, at: start - 1500, text: "Book the early train to Sintra" }],
    update: { version: VERSION, able: true, status: "idle", error: null, checked: true, latest: null, progress: 0 },
    hosts: [{ id: PC, name: "Windows PC", look: "teal", online: true, version: VERSION, status: null }],
    sound: {
      computers: [computer(PC, "Windows PC", "teal", "windows", ["Desk Microphone"]), computer(MAC, "MacBook", "sunset", "macos", ["MacBook Microphone", "Earphones"])],
      sound: { ...route(PC, MAC), follow: false }, mic: route(MAC, PC),
    },
    desk: {
      id: PC, name: "Windows PC", look: "teal", os: "windows", address: "192.0.2.4", code: null, battery: null, online: true,
      keep_awake: false, lock_together: false, stay_full_screen: false, ignore_corners: false, edge_light: true, edge_delay_ms: 60,
      locked: false, active: null, devices: [mac], scene: null,
      orbs: [],
      scenes: [
        { id: "call", name: "Call", look: "ember", sets: { sound: ends(PC, MAC), mic: ends(MAC, PC) } },
        { id: "work", name: "Work", look: "green", sets: { sound: ends(PC, MAC), mic: { on: false } } },
        { id: "movie", name: "Movie night", look: "pink", sets: { sound: ends(MAC, PC), mic: { on: false } } }],
      camera: { on: false, from: MAC, to: PC, device: "", names: ["MacBook Camera"], givers: [MAC], takers: [PC], status: "off", detail: "" },
      second: { able: true, id: null, status: "off", of: null, lenders: [MAC] }, // either can be a screen of the other
    },
  };
  const desk = s.desk, only = "That works in the installed app. This one runs inside the website.";
  let before = {};

  const wearers = () => [...s.sound.computers, ...s.hosts, ...desk.devices, desk, s, ...desk.scenes];
  function look(id, value) {
    const all = [...s.sound.computers, ...s.hosts, ...desk.devices, desk, s], was = all.find((c) => c.id === id && c.look).look;
    for (const c of all) c.look = c.id === id ? value : c.look === value ? was : c.look; // who had it takes the old one
  }
  function turn(name, changes) {
    const r = Object.assign(s.sound[name], changes);
    if (r.from === r.to || changes.from && !changes.to) r.to = r.from === PC ? MAC : PC;
    if (changes.to && !changes.from) r.from = r.to === PC ? MAC : PC;
    r.status = r.on ? "live" : "off";
  }
  function power() {
    const p = s.power, now = new Date().toTimeString().slice(0, 5);
    const timed = p.schedule && (p.from < p.to ? p.from <= now && now < p.to : now >= p.from || now < p.to);
    const found = p.battery && s.battery.percent <= p.below ? "battery" : timed ? "schedule" : null;
    if (!found) p.refused = false;
    p.why = p.on ? "hand" : p.refused ? null : found;
    p.low = Boolean(p.why);
  }

  let call; // the made-up one that uses the camera
  const acts = {
    switch: ({ id }) => { desk.active = id; desk.locked = false; },
    set_main: () => { throw new Error(only); },
    set_locked: ({ locked }) => { desk.locked = locked; },
    move_device: ({ x, y }) => Object.assign(mac, { x, y }),
    set_device: ({ key, value }) => { mac[key] = value; },
    set_look: ({ id, look: value }) => look(id || MAC, value),
    set_name: ({ name }) => { if (name.trim()) { s.name = mac.name = s.sound.computers[1].name = name.trim().slice(0, 40); } },
    set_setting: ({ key, value }) => { (key in desk ? desk : s)[key] = value; if (key === "clipboard" && !value) s.copied = []; },
    set_power: ({ changes }) => {
      if ((changes.from || s.power.from) === (changes.to || s.power.to)) throw new Error("Choose two different times.");
      const was = s.power.low;
      Object.assign(s.power, changes, { refused: changes.on === false && was });
    },
    set_sound: ({ name, changes }) => turn(name, changes.follow ? { ...changes, ...ends(PC, MAC) } : changes), // the earphones are in the MacBook
    set_second_screen: ({ id, on }) => Object.assign(desk.second, { id: on ? id : null, status: on ? "on" : "off", of: on && id === PC ? MAC : null }),
    set_camera: ({ changes }) => {
      Object.assign(desk.camera, changes);
      desk.camera.status = !desk.camera.on ? "off" : desk.camera.status === "live" ? "live" : "ready";
      clearTimeout(call);
      if (desk.camera.on) call = setTimeout(() => { desk.camera.status = "live"; refresh(); }, 1600); // a made-up call begins
    },
    use_scene: ({ id }) => {
      const scene = desk.scenes.find((one) => one.id === id);
      for (const [name, kept] of Object.entries(before)) turn(name, kept);
      before = {};
      for (const name of ["sound", "mic"]) {
        if (!scene?.sets[name]) continue;
        const { on, from, to } = s.sound[name];
        before[name] = { on, from, to };
        turn(name, { ...scene.sets[name] });
      }
      desk.scene = scene ? id : null;
    },
    add_scene: ({ id }) => {
      const now = (name) => (s.sound[name].on ? ends(s.sound[name].from, s.sound[name].to) : { on: false });
      desk.scenes.push({ id, name: "New scene", look: ["amber", "coral", "meadow", "teal"][desk.scenes.length % 4], sets: { sound: now("sound"), mic: now("mic") } });
    },
    save_orb: ({ id, name, look: value }) => {
      const old = desk.orbs.find((o) => o.id === id), fresh = { id, name: name.trim() || "My orb", look: value };
      desk.orbs = old ? desk.orbs.map((o) => (o === old ? fresh : o)) : [...desk.orbs, fresh];
      if (old) for (const one of wearers()) if (one.look === old.look) one.look = value;
    },
    remove_orb: ({ id }) => {
      const old = desk.orbs.find((o) => o.id === id);
      desk.orbs = desk.orbs.filter((o) => o !== old);
      const free = ["amber", "coral", "violet", "pine", "lagoon"].filter((one) => !wearers().some((c) => c.look === one));
      const looks = new Map();
      for (const one of wearers()) if (one.look === old.look) { if (!looks.has(one.id)) looks.set(one.id, free.shift()); one.look = looks.get(one.id); }
    },
    change_scene: ({ id, changes }) => {
      const scene = desk.scenes.find((one) => one.id === id);
      for (const [key, value] of Object.entries(changes)) {
        if (key === "name" || key === "look") scene[key] = value || scene[key];
        else if (value) scene.sets[key] = value;
        else delete scene.sets[key];
      }
    },
    remove_scene: ({ id }) => { if (desk.scene === id) acts.use_scene({ id: null }); desk.scenes = desk.scenes.filter((one) => one.id !== id); },
    copy_again: () => {},
    clear_copied: () => { s.copied = []; },
    pause_transfer: ({ id, on }) => { s.transfers.find((t) => t.id === id).paused = on; },
    stop_transfer: ({ id }) => Object.assign(s.transfers.find((t) => t.id === id), { status: "stopped", error: "Stopped.", paused: false }),
    clear_transfers: () => { s.transfers = s.transfers.filter((t) => t.status === "active"); },
    check_updates: () => {},
    show_light: () => {},
  };

  /** Show a file on its way. Only its name and size are looked at. */
  function carry(name, size, files = null) {
    const t = { id: "t" + Math.random(), name, size, files, peer: "Windows PC", incoming: false, moved: 0, status: "active", paused: false, error: null };
    s.transfers = [t, ...s.transfers].slice(0, 12);
    const speed = Math.max(size / 7, 1), begun = performance.now();
    let last = begun;
    return new Promise((done, fail) => {
      const timer = setInterval(() => {
        const now = performance.now();
        if (t.status === "stopped") { clearInterval(timer); return fail(new Error("Stopped.")); }
        if (t.paused) { last = now; return; }
        t.moved = Math.min(size, t.moved + speed * ((now - last) / 1000) * (1 + .35 * Math.sin((now - begun) / 900)));
        last = now;
        if (t.moved >= size) { t.status = "done"; clearInterval(timer); done(); }
      }, 120);
    });
  }

  let ear = null; // what the visitor's microphone hears, once they let the website listen

  /** That sound as the app gets its own: 16 bit, for the left and the right. */
  function wave() {
    if (!ear) return "";
    const heard = new Float32Array(2048), data = new Int16Array(4096);
    ear.getFloatTimeDomainData(heard);
    heard.forEach((v, i) => { data[2 * i] = data[2 * i + 1] = Math.max(-1, Math.min(1, v)) * 32767; });
    return btoa(Array.from(new Uint8Array(data.buffer), (b) => String.fromCharCode(b)).join(""));
  }

  const answer = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = async (path, options = {}) => {
    const [name, query] = String(path).split("?"), about = new URLSearchParams(query);
    if (["state", "waves"].includes(name)) await demo.sleep;
    if (name === "state") {
      power();
      mac.delays = [...mac.delays.slice(-39), 1 + Math.random() * .5];
      return answer(s);
    }
    if (name === "waves") return answer({ sound: wave(), mic: wave() });
    if (name === "panel") {
      if (about.get("height") && window.frameElement) window.frameElement.style.height = about.get("height") + "px";
      return answer({});
    }
    if (name === "folder") return answer({ browser: true });
    if (name === "send") {
      try {
        await carry(about.get("name"), Math.max(1, options.body.size), about.get("folder") ? 1 : null);
      } catch (e) {
        return answer({ error: e.message }, 400);
      }
      return answer({});
    }
    const act = name.startsWith("do/") && acts[name.slice(3)];
    if (!act) return answer({ error: only }, 400);
    try {
      act(JSON.parse(options.body || "{}"));
      return answer({});
    } catch (e) {
      return answer({ error: e.message }, 400);
    }
  };

  // The website scrolls on when the mouse is over the desk. In the app, this moves the desk.
  addEventListener("wheel", (e) => e.ctrlKey || e.metaKey || e.stopImmediatePropagation(), { capture: true });

  // Here a ball of colour is there to be pressed, and only its name changes the computer.
  addEventListener("DOMContentLoaded", () => {
    const rules = document.createElement("style");
    rules.textContent = ".orb { cursor: pointer; }"
      // On a phone the page scrolls only a little: it begins with the desk, and what a scene sets comes right after the one that is on.
      + "@media (max-width: 560px) { .scenes-main, #scenes { display: contents; } #scenes .tile { order: 2; height: 332px; } #scenes .selected { order: 0; } #scene { order: 1; } .mates { display: none; } }";
    document.head.append(rules);
  });

  /** A press there, as if by a finger. Nothing is switched by it. */
  const press = (clientX, clientY) => document.elementFromPoint(clientX, clientY)?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, clientX, clientY }));

  /** The balls of colour show one after the other that they answer to a press. */
  function greet() {
    [...document.querySelectorAll("#page-sound .orb canvas")].forEach((ball, i) => setTimeout(() => {
      const { left, top, width } = ball.getBoundingClientRect();
      if (width) ball.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, clientX: left + width * .35, clientY: top + width * .4 }));
    }, 500 + i * 220));
  }

  /** What the website shows as one scrolls: a page, with something going on there. */
  const pages = {
    desk: () => show("desk"),
    files: () => { show("files"); if (!s.transfers.some((t) => t.name === "Lisbon photos")) carry("Lisbon photos", 2.4e8, 48).catch(() => {}); },
    sound: () => { show("sound"); turn("sound", { on: true }); turn("mic", { on: true }); },
    camera: () => { show("camera"); acts.set_camera({ changes: { on: true } }); },
    scenes: () => { show("scenes"); if (!desk.scene) acts.use_scene({ id: "call" }); },
  };
  let wanted, awake, sleep = null; // resolved once the window can be seen again
  return {
    go: async (page) => {
      wanted = page;
      resting = () => false; // a visitor may only look
      if (!state || sleep) await refresh();
      if (wanted !== page) return; // scrolled on meanwhile
      pages[page]();
      await refresh();
      if (page === "sound") greet();
    },
    press,
    /** Listen to the visitor from now on, or no longer. */
    listen: (sound) => { ear = sound; if (sound) pages.sound(); },
    look: (value) => { s.appearance = value; if (state && !sleep) refresh(); },
    /** Out of sight, it stops asking for news, and with that everything it draws. */
    seen: (yes, shown) => {
      if (!yes) sleep ||= new Promise((done) => { awake = done; });
      else if (sleep) { sleep = null; awake(); }
      if (typeof Orb !== "undefined") { [Orb.asleep, Orb.shown] = [!yes, Math.min(1, shown)]; Orb.go(); }
    },
    get sleep() { return sleep; },
  };
})();
