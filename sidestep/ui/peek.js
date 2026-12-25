"use strict";
/* The small window that shows another computer's screen. */

const asked = new URLSearchParams(location.search), of = asked.get("id");
const display = asked.get("what") === "display"; // this whole computer is a screen of the other one
let now = { status: "", cursor: null, detail: "" }; // what is known of the picture
let seen = false; // whether there is a picture

// A Mac keeps the strip beside its camera to itself.
const isFull = () => innerWidth >= screen.width && innerHeight >= screen.height - (state?.os === "macos" ? 45 : 1);

/** Without a margin before anything is asked for: a picture that is a little too small would be stretched, and so blurred. */
function shape() {
  document.body.classList.toggle("full", display || isFull());
  document.body.classList.toggle("display", display);
}
shape();

/** As many pixels as fit here, in steps, so that resizing does not keep starting over. */
function wanted() {
  const wide = $("view").clientWidth * devicePixelRatio;
  if (display) return Math.min(2560, Math.round(wide)); // that screen is made for this one
  return [800, 1280, 1920, 2560].find((step) => wide <= step * 1.1) || 3840;
}

/** The picture as large as it goes, and the cursor on it. */
function fit() {
  const { width, height } = $("picture"), { clientWidth, clientHeight } = $("view");
  const scale = Math.min(clientWidth / width, clientHeight / height);
  Object.assign($("screen").style, { width: width * scale + "px", height: height * scale + "px" });
  $("pointer").style.visibility = now.cursor ? "" : "hidden";
  if (now.cursor) $("pointer").style.translate = `${now.cursor[0] * width * scale}px ${now.cursor[1] * height * scale}px`;
}

function draw() {
  const live = now.status === "live" && seen, was = $("screen").hidden;
  $("screen").hidden = !live;
  $("waiting").hidden = live;
  say($("live"), live ? display ? `A screen of ${find(of)?.name ?? "the other computer"}` : "Live" : now.status === "failed" ? "Not available" : "Connecting");
  $("live").classList.toggle("on", live);
  say($("waiting-why"), now.status === "failed" ? now.detail : "Connecting to its screen");
  if (live && was) reveal([$("screen")]);
  if (live && was && display) moving(8000); // to read how to get back
  if (live) fit();
}

function render() {
  applyTheme();
  const c = find(of);
  shape();
  $("fill").hidden = display;
  // While the mouse of the main computer is on the other one, it cannot reach a button here.
  $("way-back").hidden = !display || state.role !== "host";
  $("stop").hidden = !display || (state.role === "host" && Boolean(state.active));
  $("way-back").textContent = `Ctrl + ${state.os === "macos" ? "Option" : "Alt"} + Esc brings ${state.name} back`;
  $("fill").textContent = isFull() ? "Make it small" : "Fill the screen";
  $("go").hidden = display || !c || !desk?.online;
  if (!c) return;
  document.title = c.name;
  $("picture").ariaLabel = `The screen of ${c.name}`;
  $("waiting").className = `aura ${c.look}`;
  $("waiting-name").textContent = c.name;
  const there = hasCursor(c), back = there && !c.main;
  $("go").disabled = there && c.main;
  $("go").textContent = back ? "Bring cursor back" : there ? "The cursor is there" : "Move cursor there";
  $("go").onclick = () => run("switch", { id: back || c.main ? null : c.id });
}

async function refresh() {
  if (document.hidden) return;
  try {
    await fetchState();
  } catch {
    return; // the picture stops too, and says so
  }
  render();
}

const fill = async () => {
  const { browser } = await request("watch", { method: "POST" });
  if (browser) document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
};
$("stop").onclick = () => run("set_second_screen", { id: state.id, on: false });
$("fill").onclick = () => fill().catch((e) => toast(e.message));
addEventListener("keydown", async (e) => {
  if (e.key !== "Escape" || display) return;
  if (isFull()) fill();
  else if ((await request("watch?close", { method: "POST" })).browser) close();
});
addEventListener("resize", () => { if (state) render(); fit(); });
addEventListener("contextmenu", (e) => e.preventDefault());

// In full screen the bar shows only while the mouse moves.
let idle;
let until = 0;
function moving(time) {
  document.body.classList.add("moving");
  until = Math.max(until, performance.now() + time);
  clearTimeout(idle);
  idle = setTimeout(() => document.body.classList.remove("moving"), until - performance.now());
}
addEventListener("pointermove", () => moving(2200));
addEventListener("pointerdown", (e) => {
  moving(2200);
  // The cursor came back by itself, as after the lock screen.
  if (display && state?.role === "host" && !e.target.closest("#bar")) run("switch", { id: of });
});

refresh();
keepRefreshing();
document.addEventListener("visibilitychange", refresh);

/* The screen itself: video, or pictures from a computer that makes none. */

const NAMES = { hevc: "hev1.1.6.L156.B0", h264: "avc1.640033" }; // as the window's decoder calls them
const brush = $("picture").getContext("2d", { alpha: false });
let playable = []; // the kinds of video that work here
let measured = []; // the last second: when each picture was drawn, and how old it was

function show(picture, width, height, about, begun) {
  const canvas = $("picture");
  if (canvas.width !== width || canvas.height !== height) [canvas.width, canvas.height] = [width, height];
  brush.drawImage(picture, 0, 0, width, height);
  picture.close();
  seen = true;
  const at = performance.now();
  measured.push({ at, old: (about.took ?? 0) + (about.trip ?? 0) + at - begun, about });
}

/** How it is going, while the picture moves. */
function count() {
  const at = performance.now();
  measured = measured.filter((m) => at - m.at < 1000);
  if (measured.length < 10) return; // too few to say
  const usual = (of) => Math.round(measured.map(of).sort((a, b) => a - b)[measured.length >> 1]);
  const { codec, width, height, how } = measured.at(-1).about;
  say($("speed"), `${measured.length} per second, ${usual((m) => m.old)} ms`);
  $("speed").title = codec === "jpeg" ? "Pictures" : `${{ hevc: "H.265", h264: "H.264" }[codec]}, ${width} x ${height}, ${usual((m) => m.about.took ?? 0)} ms to make, ${usual((m) => m.about.trip ?? 0)} ms there and back, ${how}`;
}
setInterval(count, 1000);

const BEHIND = 30; // pictures that may wait to be played, half a second

/** Plays packets of video on the canvas. */
class Player {
  constructor(fail, late) { this.fail = fail; this.late = late; this.waiting = new Map(); this.time = 0; }

  play(about, data) {
    const kind = `${about.codec} ${about.width} ${about.height}`;
    if (about.key && kind !== this.kind) {
      this.stop();
      this.kind = kind;
      this.decoder = new VideoDecoder({
        output: (frame) => {
          const { about, begun } = this.waiting.get(frame.timestamp) ?? { about: {}, begun: performance.now() };
          for (const at of this.waiting.keys()) if (at <= frame.timestamp) this.waiting.delete(at); // and any it left out
          show(frame, about.width ?? frame.displayWidth, about.height ?? frame.displayHeight, about, begun);
          draw();
        },
        error: () => this.fail(about.codec),
      });
      this.decoder.configure({ codec: NAMES[about.codec], codedWidth: about.width, codedHeight: about.height, optimizeForLatency: true });
    }
    if (this.decoder?.state !== "configured") return;
    const timestamp = this.time += 16667;
    this.waiting.set(timestamp, { about, begun: performance.now() });
    this.decoder.decode(new EncodedVideoChunk({ type: about.key ? "key" : "delta", timestamp, data }));
    if (this.waiting.size > BEHIND) this.late(); // more would only add to the delay and fill the memory
  }

  stop() {
    if (this.decoder && this.decoder.state !== "closed") this.decoder.close();
    this.decoder = this.kind = null;
    this.waiting.clear();
  }
}

/** Reads the parts that the server sends, see _film in window.py. */
async function* parts(body) {
  const reader = body.getReader();
  let held = new Uint8Array(0);
  async function take(size) {
    if (held.length < size) {
      const got = [held];
      let length = held.length;
      while (length < size) {
        const { value, done } = await reader.read();
        if (done) return null;
        got.push(value);
        length += value.length;
      }
      held = new Uint8Array(length);
      let at = 0;
      for (const piece of got) { held.set(piece, at); at += piece.length; }
    }
    const piece = held.subarray(0, size);
    held = held.subarray(size);
    return piece;
  }
  const length = async () => {
    const four = await take(4);
    return four && new DataView(four.buffer, four.byteOffset, 4).getUint32(0);
  };
  while (true) {
    const size = await length(), about = size && await take(size);
    if (!about) return;
    const more = await length(), data = more === null ? null : await take(more);
    if (!data) return;
    yield [JSON.parse(new TextDecoder().decode(about)), data];
  }
}

async function follow() {
  for (const codec in NAMES) {
    try {
      if ((await VideoDecoder.isConfigSupported({ codec: NAMES[codec], codedWidth: 1920, codedHeight: 1080, optimizeForLatency: true })).supported) playable.push(codec);
    } catch { /* an old system; it gets pictures */ }
  }
  while (true) {
    if (document.hidden) { await new Promise((done) => setTimeout(done, 200)); continue; }
    const stop = new AbortController(), width = wanted();
    const player = new Player((codec) => { playable = playable.filter((c) => c !== codec); stop.abort(); },
      () => stop.abort()); // and start over with the newest picture
    let settle;
    const changed = () => {
      clearTimeout(settle);
      settle = setTimeout(() => { if (document.hidden || wanted() !== width) stop.abort(); }, 300);
    };
    const room = new ResizeObserver(changed); // the window, or only what is left of it for the picture
    room.observe($("view"));
    document.addEventListener("visibilitychange", changed);
    try {
      const answer = await fetch("film?" + new URLSearchParams({ of, width, video: playable, what: display ? "display" : "film" }), { signal: stop.signal });
      for await (const [about, data] of parts(answer.body)) {
        now = { status: about.status, detail: about.detail, cursor: about.cursor };
        if (about.codec === "jpeg") {
          const begun = performance.now(), picture = await createImageBitmap(new Blob([data], { type: "image/jpeg" }));
          show(picture, picture.width, picture.height, about, begun);
        } else if (about.codec) {
          player.play(about, data.slice());
        }
        draw();
      }
      throw new Error();
    } catch {
      if (!stop.signal.aborted) {
        now = { status: "", cursor: null, detail: "" };
        draw();
        await new Promise((done) => setTimeout(done, 1000));
      }
    } finally {
      stop.abort();
      player.stop();
      room.disconnect();
      document.removeEventListener("visibilitychange", changed);
    }
  }
}
follow();
