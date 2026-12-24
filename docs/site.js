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
