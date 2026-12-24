"use strict";
/* The small window that shows another computer's screen. */

const of = new URLSearchParams(location.search).get("id");
const brush = $("picture").getContext("2d");
const now = { number: 0, status: "", cursor: "", detail: "" };

// A Mac keeps the strip beside its camera to itself.
const isFull = () => innerWidth >= screen.width && innerHeight >= screen.height - (state?.os === "macos" ? 45 : 1);

/** As many pixels as fit here, in steps, so that resizing does not keep starting over. */
function wanted() {
  const wide = $("view").clientWidth * devicePixelRatio;
  return [800, 1280, 1920, 2560].find((step) => wide <= step * 1.1) || 3840;
}

/** The picture as large as it goes, and the cursor on it. */
function fit() {
  const { width, height } = $("picture"), { clientWidth, clientHeight } = $("view");
  const scale = Math.min(clientWidth / width, clientHeight / height);
  Object.assign($("screen").style, { width: width * scale + "px", height: height * scale + "px" });
  const [x, y] = now.cursor.split(",");
  $("pointer").style.visibility = now.cursor ? "" : "hidden";
  if (now.cursor) $("pointer").style.translate = `${x * width * scale}px ${y * height * scale}px`;
}

async function follow() {
  while (true) {
    if (document.hidden) {
      await new Promise((done) => document.addEventListener("visibilitychange", done, { once: true }));
      continue;
    }
    try {
      const answer = await fetch("look?" + new URLSearchParams({ of, after: now.number, cursor: now.cursor, status: now.status, width: wanted() }));
      if (!answer.ok) throw new Error();
      const said = (name) => answer.headers.get("X-" + name);
      const blob = await answer.blob();
      if (blob.size) {
        const picture = await createImageBitmap(blob), size = $("picture");
        if (size.width !== picture.width || size.height !== picture.height) [size.width, size.height] = [picture.width, picture.height];
        brush.drawImage(picture, 0, 0);
        picture.close();
        now.number = Number(said("Number"));
      }
      Object.assign(now, { cursor: said("Cursor"), status: said("Status"), detail: decodeURIComponent(said("Detail")) });
      draw();
    } catch {
      now.status = "";
      now.detail = "";
      draw();
      await new Promise((done) => setTimeout(done, 1000));
    }
  }
}

function draw() {
  const live = now.status === "live" && now.number > 0, was = $("screen").hidden;
  $("screen").hidden = !live;
  $("waiting").hidden = live;
  say($("live"), live ? "Live" : now.status === "failed" ? "Not available" : "Connecting");
  $("live").classList.toggle("on", live);
  say($("waiting-why"), now.status === "failed" ? now.detail : "Connecting to its screen");
  if (live && was) reveal([$("screen")]);
  if (live) fit();
}

function render() {
  applyTheme();
  const c = find(of);
  document.body.classList.toggle("full", isFull());
  $("fill").textContent = isFull() ? "Make it small" : "Fill the screen";
  $("go").hidden = !c || !desk?.online;
  if (!c) return;
  document.title = c.name;
  $("picture").ariaLabel = `The screen of ${c.name}`;
  $("waiting").className = `aura ${c.look}`;
  $("waiting-name").textContent = c.name;
  const there = hasCursor(c), back = there && !c.main;
  $("go").disabled = there && c.main;
  $("go").textContent = back ? "Come back" : there ? "You are there" : "Go there";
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
$("fill").onclick = () => fill().catch((e) => toast(e.message));
addEventListener("keydown", async (e) => {
  if (e.key !== "Escape") return;
  if (isFull()) fill();
  else if ((await request("watch?close", { method: "POST" })).browser) close();
});
addEventListener("resize", () => { if (state) render(); fit(); });
addEventListener("contextmenu", (e) => e.preventDefault());

// In full screen the bar shows only while the mouse moves.
let idle;
addEventListener("pointermove", () => {
  document.body.classList.add("moving");
  clearTimeout(idle);
  idle = setTimeout(() => document.body.classList.remove("moving"), 2200);
});

refresh();
setInterval(refresh, 500);
document.addEventListener("visibilitychange", refresh);
follow();
