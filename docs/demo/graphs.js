"use strict";

/* The moving graphics, drawn on canvases. Each draws real data; see app.js for where it comes from.
   Sizes are the design's, times .68 like everything else. */

const GREEN = "#35a53a"; // 3 : 1 on white

/** Clear a canvas and return what is needed to draw on it, or null while it is not on screen. */
function sheet(canvas) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width || !height) return null;
  const scale = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
  }
  const g = canvas.getContext("2d");
  g.setTransform(scale, 0, 0, scale, 0, 0);
  g.clearRect(0, 0, width, height);
  g.globalAlpha = 1;
  g.shadowBlur = 0;
  g.setLineDash([]);
  g.lineCap = g.lineJoin = "round";
  g.fillStyle = g.strokeStyle = getComputedStyle(canvas).color;
  return { g, width, height };
}

function dot(g, x, y, r, color) {
  if (color) g.fillStyle = color;
  g.beginPath();
  g.arc(x, y, r, 0, Math.PI * 2);
  g.fill();
}

function line(g, points) {
  g.beginPath();
  points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.stroke();
}

/* Numbers drawn in dots, five across and seven down */

const GLYPHS = {
  0: "01110 10001 10001 10001 10001 10001 01110", 1: "00100 01100 00100 00100 00100 00100 01110",
  2: "01110 10001 00001 00110 01000 10000 11111", 3: "01110 10001 00001 00110 00001 10001 01110",
  4: "10001 10001 10001 01111 00001 00001 00001", 5: "11111 10000 11110 00001 00001 10001 01110",
  6: "01110 10000 10000 11110 10001 10001 01110", 7: "11111 00001 00001 00010 00100 00100 00100",
  8: "01110 10001 10001 01110 10001 10001 01110", 9: "01110 10001 10001 01111 00001 00001 01110",
  "%": "11001 11001 00010 00100 01000 10011 10011",
};

function drawDots(node, text, label = text) {
  if (node.dataset.text === text) return;
  node.dataset.text = text;
  node.setAttribute("role", "img");
  node.setAttribute("aria-label", label);
  node.replaceChildren(...[...text].map((character) => {
    const rows = (GLYPHS[character] || "").split(" ");
    const glyph = svg("svg", { viewBox: rows.length > 1 ? "0 0 50 70" : "0 0 14 70" });
    rows.forEach((row, y) => [...row].forEach((dot, x) => {
      if (dot === "1") glyph.append(svg("circle", { cx: x * 10 + 5, cy: y * 10 + 5, r: 3.7 }));
    }));
    return glyph;
  }));
  return node;
}

/* Sound */

/** Turns the last moments of a sound into what moves the balls of colour in orbs.js. */
class Sound {
  level = 0; // 0 to 1
  hits = []; // the latest drums, notes and syllables: when, how strong and how high, both 0 to 1
  usual = [0, 0, 0]; // how loud its low, middle and high notes have been lately
  playing = false;

  /** base64 is stereo, 16 bit; empty while nothing plays. */
  hear(base64) {
    const wave = new Float32Array(2048);
    if (base64) {
      const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
      const samples = new Int16Array(bytes.buffer);
      for (let i = 0; i < wave.length && 2 * i + 1 < samples.length; i++) {
        wave[i] = (samples[2 * i] + samples[2 * i + 1]) / 65536;
      }
    }
    const strength = Math.sqrt(wave.reduce((sum, v) => sum + v * v, 0) / wave.length);
    this.goal = Math.min(1, Math.max(0, (20 * Math.log10(strength + 1e-6) + 54) / 48)); // -54 to -6 dB
    this.#listen(this.#spectrum(wave), performance.now());
  }

  /** Drums, notes and syllables stand out from what was just heard, each among the low, the middle or the high notes. */
  #listen(bands, now) {
    this.hits = this.hits.filter((hit) => now - hit.at < 3000);
    // Where among the notes it got louder: 0 for a deep drum, 1 for a hiss.
    const more = Array.from(bands, (v, i) => Math.max(0, v - (this.before?.[i] || 0)) ** 2);
    const high = more.reduce((sum, v, i) => sum + v * i, 0) / (more.reduce((a, b) => a + b, 0) || 1) / (more.length - 1);
    this.before = bands;
    [[0, 7], [7, 15], [15, 24]].forEach(([from, to], part) => {
      const notes = bands.slice(from, to).sort().slice(-4); // a note is in few of them
      const loud = notes.reduce((a, b) => a + b, 0) / notes.length;
      const force = Math.min(1, (loud - this.usual[part]) * 3.6) * (.55 + .45 * this.goal);
      this.usual[part] += (loud - this.usual[part]) * (loud > this.usual[part] ? .5 : .3);
      const before = this.hits.findLast((hit) => hit.part === part), latest = this.hits.at(-1);
      if (before && now - before.at < 110) before.force = Math.max(before.force, force); // still getting louder
      else if (force > .22 && !(before && now - before.at < 230) && !(latest && now - latest.at < 170)) {
        this.hits.push({ at: now, part, force, high });
      }
    });
  }

  /** How loud each of 24 ranges of notes is, low to high, 0 to 1. */
  #spectrum(wave) {
    const n = wave.length, re = new Float32Array(n), im = new Float32Array(n);
    for (let i = 0, j = 0; i < n; i++) {
      re[j] = wave[i] * (.5 - .5 * Math.cos((2 * Math.PI * i) / n));
      let bit = n >> 1;
      while (j & bit) { j ^= bit; bit >>= 1; }
      j |= bit;
    }
    for (let size = 2; size <= n; size *= 2) {
      for (let k = 0; k < size / 2; k++) {
        const c = Math.cos((-2 * Math.PI * k) / size), s = Math.sin((-2 * Math.PI * k) / size);
        for (let a = k; a < n; a += size) {
          const b = a + size / 2, x = re[b] * c - im[b] * s, y = re[b] * s + im[b] * c;
          re[b] = re[a] - x; im[b] = im[a] - y;
          re[a] += x; im[a] += y;
        }
      }
    }
    const count = 24, hz = 48000 / n;
    const edge = (i) => 60 * (12000 / 60) ** (i / count);
    return Float32Array.from({ length: count }, (_, i) => {
      const from = Math.max(1, Math.round(edge(i) / hz)), to = Math.max(from + 1, Math.round(edge(i + 1) / hz));
      let most = 0;
      for (let b = from; b < to; b++) most = Math.max(most, Math.hypot(re[b], im[b]));
      // High notes are naturally weaker, so they are raised to be seen.
      const db = 20 * Math.log10(most / (n / 4) + 1e-6) + i * .8;
      return Math.min(1, Math.max(0, (db + 62) / 50));
    });
  }

  /** Move towards what was last heard: up quickly, down slowly. */
  ease() {
    if (this.goal !== undefined) this.level += (this.goal - this.level) * (this.goal > this.level ? .45 : .12);
  }
}

/* Numbers over time */

/** The glowing dot at the newest value. */
function glow(g, x, y) {
  g.fillStyle = "rgb(220 247 43 / .45)";
  dot(g, x, y, 8);
  dot(g, x, y, 4.6, "#fff");
  dot(g, x, y, 3.4, GREEN);
}

function shade(g, points, height) {
  const fade = g.createLinearGradient(0, Math.min(...points.map((p) => p[1])), 0, height);
  fade.addColorStop(0, "rgb(53 165 58 / .24)");
  fade.addColorStop(1, "rgb(53 165 58 / 0)");
  g.fillStyle = fade;
  g.beginPath();
  g.moveTo(points[0][0], height);
  for (const p of points) g.lineTo(...p);
  g.lineTo(points.at(-1)[0], height);
  g.fill();
}

/** A smooth line, the newest value on the right. slots is how many values fill the width. */
function drawTrend(canvas, values, slots) {
  const s = sheet(canvas);
  if (!s || !values.length) return;
  const { g, width, height } = s, right = width - 9, most = Math.max(10, ...values) * 1.15;
  g.globalAlpha = .25;
  g.lineWidth = 1;
  g.setLineDash([2, 3]);
  for (let i = 0; i < 5; i++) line(g, [[1 + ((right - 1) * i) / 4, 2], [1 + ((right - 1) * i) / 4, height]]);
  g.setLineDash([]);
  g.globalAlpha = 1;
  // Each point is averaged with its neighbours, so that single hiccups do not make it jagged.
  const smooth = values.map((v, i) => i === values.length - 1 ? v : (v * 2 + (values[i - 1] ?? v) + values[i + 1]) / 4);
  const knots = smooth.map((v, i) => [right - ((smooth.length - 1 - i) * right) / (slots - 1), height - 3 - (v / most) * (height - 14)]);
  if (knots.length === 1) knots.unshift([knots[0][0] - 4, knots[0][1]]);
  const points = [knots[0]];
  for (let i = 1; i < knots.length; i++) {
    const [a, b] = [knots[i - 1], knots[i]];
    for (let k = 1; k <= 6; k++) {
      const t = k / 6;
      points.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t * t * (3 - 2 * t)]);
    }
  }
  shade(g, points, height);
  g.strokeStyle = GREEN;
  g.lineWidth = 1.7;
  line(g, points);
  glow(g, ...points.at(-1));
}

/** The same in steps, filling the width with however many values there are. */
function drawSteps(canvas, values) {
  const s = sheet(canvas);
  if (!s || !values.length) return;
  const { g, width, height } = s, right = width - 9, most = Math.max(1, ...values), wide = right / values.length;
  const points = values.flatMap((v, i) => {
    const y = height - 6 - (v / most) * (height - 18);
    return [[i * wide, y], [(i + 1) * wide, y]];
  });
  shade(g, points, height);
  g.strokeStyle = GREEN;
  g.lineWidth = 1.7;
  g.lineJoin = "miter";
  line(g, points);
  glow(g, ...points.at(-1));
}

/** Rays with coloured dots that light up around the circle. done is 0 to 1. */
function drawBurst(canvas, done) {
  const s = sheet(canvas);
  if (!s) return;
  const { g, width, height } = s, size = Math.min(width, height) / 2 - 3, rays = 36;
  const colors = ["#e8708a", "#f29a5c", "#7fb2f7", GREEN];
  for (let i = 0; i < rays; i++) {
    const angle = (i / rays) * 2 * Math.PI - Math.PI / 2, x = Math.cos(angle), y = Math.sin(angle);
    const at = (r) => [width / 2 + x * r * size, height / 2 + y * r * size];
    g.globalAlpha = .18;
    g.lineWidth = 1;
    line(g, [at(.5), at(1)]);
    const lit = Math.min(1, Math.max(0, done * rays - i));
    if (!lit) continue;
    // Scattered, yet the same every time.
    g.globalAlpha = lit;
    dot(g, ...at(.58 + ((i * 7) % 10) * .032), 2.9, colors[(i * 3 + (i >> 2)) % 4]);
    if (i % 3 === 0) {
      g.globalAlpha = lit * .55;
      dot(g, ...at(.93), 2.2, colors[(i + 2) % 4]);
    }
  }
}
