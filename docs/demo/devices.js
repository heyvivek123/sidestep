"use strict";

/* The computers on the desk, as solid things that turn: a laptop or a screen on a stand. Their bodies are drawn by the
   graphics card, one picture each and only while they move. Their displays are ordinary elements laid exactly over
   them, so that they show the same gradients as everywhere else. */

const CAMERA = 7, SPAN = 2.95; // distance from the middle, and how much of the model a picture's width shows
const LEAN = .3; // how far a laptop's lid leans back

const KINDS = {
  laptop: { id: 0, pitch: .3, lift: .13, display: (x, y) => {
    const up = .655 + y * .575, out = .024;
    return [x * .95, -.62 + up * Math.cos(LEAN) + out * Math.sin(LEAN), -.42 - up * Math.sin(LEAN) + out * Math.cos(LEAN)];
  } },
  monitor: { id: 1, pitch: .12, lift: .02, display: (x, y) => [x * 1.13, .2 + y * .66, .04] },
};

const SHADER = `
precision highp float;
uniform vec2 size;
uniform mat3 turn;
uniform float kind, dark, faint, lift;

float slab(vec2 flat2, float across, vec2 reach, float corner, float thick) {
  vec2 q = abs(flat2) - reach + corner;
  float edge = length(max(q, 0.)) + min(max(q.x, q.y), 0.) - corner;
  vec2 w = vec2(edge, abs(across) - thick);
  return length(max(w, 0.)) + min(max(w.x, w.y), 0.) - .012;
}
float laptop(vec3 p) {
  float base = slab(p.xz - vec2(0., .26), p.y + .645, vec2(1., .68), .09, .018);
  vec2 q = p.yz - vec2(-.62, -.42);
  float up = q.x * cos(${LEAN}) - q.y * sin(${LEAN}), out1 = q.x * sin(${LEAN}) + q.y * cos(${LEAN});
  return min(base, slab(vec2(p.x, up - .655), out1, vec2(1., .635), .08, .01));
}
float monitor(vec3 p) {
  float panel = slab(vec2(p.x, p.y - .2), p.z, vec2(1.18, .71), .08, .022);
  float neck = slab(vec2(p.x, p.z + .1), p.y + .6, vec2(.15, .035), .03, .3);
  float foot = slab(vec2(p.x, p.z + .02), p.y + .9, vec2(.46, .3), .12, .008);
  return min(panel, min(neck, foot));
}
float shape(vec3 p) { return kind < .5 ? laptop(p) : monitor(p); }

float hash(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
float noise(vec3 p) {
  vec3 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
    mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

void main() {
  vec2 at = (gl_FragCoord.xy / size.x - vec2(.5, .5 * size.y / size.x)) * ${SPAN} - vec2(0., lift);
  vec3 from = vec3(0., 0., ${CAMERA}.) * turn, ray = normalize(vec3(at, -${CAMERA}.)) * turn;
  vec3 light = normalize(vec3(-.55, .8, .6)) * turn;
  float t = ${CAMERA}. - 2.2, d;
  for (int i = 0; i < 160; i++) {
    d = shape(from + ray * t);
    if (d < .0008 || t > ${CAMERA}. + 2.6) break;
    t += d * .9;
  }
  float ground = kind < .5 ? -.68 : -.93;
  if (d > .0015) {
    // The shadow it stands on.
    float g = (ground - from.y) / ray.y;
    vec3 p = from + ray * g;
    float near = shape(p + vec3(0., .05, 0.));
    float shadow = g > 0. ? .34 * exp(-max(near, 0.) * 5.) * smoothstep(1.7, .5, length(p.xz)) * smoothstep(0., .14, gl_FragCoord.y / size.y) : 0.;
    gl_FragColor = vec4(vec3(0.), shadow * faint * mix(1., 1.6, dark));
    return;
  }
  vec3 p = from + ray * t;
  vec2 e = vec2(.0015, 0.);
  vec3 n = normalize(vec3(shape(p + e.xyy) - shape(p - e.xyy), shape(p + e.yxy) - shape(p - e.yxy), shape(p + e.yyx) - shape(p - e.yyx)));
  float cloud = noise(p * 1.7 + 3.);
  float lit = pow(.5 + .5 * dot(n, light), 2.);
  float rim = pow(1. - max(dot(n, -ray), 0.), 3.);
  float tone = .055 + lit * lit * .3 + rim * .5 + (cloud - .5) * .1;

  if (kind < .5 && n.y > .8) {
    // Keys and a trackpad.
    vec2 k = vec2(p.x / .84, (p.z + .27) / .56);
    if (abs(k.x) < 1. && k.y > 0. && k.y < 1.) {
      vec2 cell = abs(fract(vec2((k.x + 1.) * 6.5, k.y * 5.)) - .5);
      tone -= .13 * smoothstep(.46, .38, max(cell.x, cell.y));
    }
    vec2 pad = abs(p.xz - vec2(0., .62)) - vec2(.3, .2);
    tone += .07 * smoothstep(.012, 0., abs(max(pad.x, pad.y)));
  }
  // Like the figure, it dissolves into mist away from the light.
  float far = kind < .5 ? (p.z * .8 + p.x * .3) * step(p.y, -.6) : (-p.y - .45) * 1.5 + p.x * .5 * step(p.y, -.55);
  float mist = smoothstep(.05, 1.15, far + (cloud - .5) * .35);
  vec3 color = mix(vec3(.86, .93, 1.) * tone + vec3(.012, .01, .008), vec3(.93, .96, 1.) * (.92 - tone * .75), dark);
  float alpha = (1. - mist * .85) * faint;
  gl_FragColor = vec4(color * alpha, alpha);
}`;

let studio; // the one drawing context everything solid or soft shares, or null where there is none

function openStudio() {
  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl", { alpha: true, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  canvas.addEventListener("webglcontextlost", () => { studio = undefined; });
  return { canvas, gl, brushes: {} };
}

/** The drawing context, ready to draw with one shader, and where the values it takes go. Null where that is not possible. */
function brush(name, source, values) {
  if (studio === undefined) studio = openStudio();
  if (!studio) return null;
  const { canvas, gl, brushes } = studio;
  if (brushes[name] === undefined) {
    const program = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER, "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }"], [gl.FRAGMENT_SHADER, source]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
    }
    gl.bindAttribLocation(program, 0, "p");
    gl.linkProgram(program);
    brushes[name] = gl.getProgramParameter(program, gl.LINK_STATUS)
      ? { program, at: Object.fromEntries(values.map((value) => [value, gl.getUniformLocation(program, value)])) } : null;
  }
  if (!brushes[name]) return null;
  if (studio.holds !== name) gl.useProgram(brushes[name].program);
  studio.holds = name;
  return { canvas, gl, at: brushes[name].at };
}

/** The CSS transform that lays a box of that size exactly over four points: top left, top right, bottom right, bottom left. */
function overlay(width, height, [a, b, c, d]) {
  const [sx, sy] = [a[0] - b[0] + c[0] - d[0], a[1] - b[1] + c[1] - d[1]];
  const [x1, y1, x2, y2] = [b[0] - c[0], b[1] - c[1], d[0] - c[0], d[1] - c[1]];
  const all = x1 * y2 - x2 * y1, g = (sx * y2 - x2 * sy) / all, h = (x1 * sy - sx * y1) / all;
  return `matrix3d(${[
    (b[0] - a[0] + g * b[0]) / width, (b[1] - a[1] + g * b[1]) / width, 0, g / width,
    (d[0] - a[0] + h * d[0]) / height, (d[1] - a[1] + h * d[1]) / height, 0, h / height,
    0, 0, 1, 0, a[0], a[1], 0, 1].map((v) => v.toFixed(7)).join()})`;
}

/** A computer that can be turned. node holds its body, and the element that becomes its display. */
class Device {
  now = { yaw: 0, pitch: 0 };
  rest = { yaw: 0, pitch: 0 }; // how it stands when left alone
  goal = null; // where it is being turned to, if it is
  push = { yaw: 0, pitch: 0 }; // from being dragged; fades by itself
  drawn = "";
  static hurried = 900; // dots across, for a picture that is replaced at once. The website has fewer on a phone

  constructor(node, face) {
    this.node = node;
    this.body = document.createElement("canvas");
    this.face = face;
    node.prepend(this.body, face);
    new ResizeObserver(() => {
      if (!this.kind) return;
      this.draw(true);
      clearTimeout(this.finish);
      this.finish = setTimeout(() => this.moving || this.draw(), 150);
    }).observe(this.body);
  }

  set({ laptop, yaw, faint }) {
    const fresh = !this.kind;
    this.kind = laptop ? KINDS.laptop : KINDS.monitor;
    this.faint = faint;
    this.rest = { yaw, pitch: this.kind.pitch };
    if (fresh) this.now = { ...this.rest };
    this.move();
  }

  /** Turn towards where it should be, until it is there. */
  move() {
    if (this.moving) return;
    this.moving = true;
    const step = () => {
      const to = this.goal || this.rest;
      let left = 0;
      for (const way of ["yaw", "pitch"]) {
        const gap = to[way] + this.push[way] - this.now[way];
        this.now[way] += still.matches ? gap : gap * .16;
        this.push[way] *= .88;
        left += Math.abs(gap) + Math.abs(this.push[way]);
      }
      this.moving = left > .002 && this.node.isConnected && !document.hidden;
      this.draw(this.moving);
      if (this.moving) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  /** hurried draws a large picture less finely, for one that is replaced at once. */
  draw(hurried = false) {
    const width = this.body.clientWidth, height = this.body.clientHeight;
    if (!width || !height) return;
    const { yaw, pitch } = this.now, dark = document.documentElement.dataset.theme === "dark";
    const ratio = devicePixelRatio || 1, [pw, ph] = [Math.round(width * ratio), Math.round(height * ratio)];
    const fine = Math.min(2, (hurried ? Device.hurried : 2200) / pw);
    const looks = [width, height, yaw.toFixed(3), pitch.toFixed(3), dark, this.faint, this.kind.id, ratio, fine].join();
    if (looks === this.drawn) return;
    this.drawn = looks;
    const [cy, sy, cp, sp] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)];

    const shown = ([x, y, z]) => {
      const [u, w] = [cy * x + sy * z, cy * z - sy * x], [v, deep] = [cp * y - sp * w, sp * y + cp * w];
      const scale = (CAMERA / (CAMERA - deep)) * (width / SPAN);
      return [width / 2 + u * scale, height / 2 - v * scale - this.kind.lift * (width / SPAN)];
    };
    const { offsetWidth: w, offsetHeight: h } = this.face;
    const [a, b, c, e] = [[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([x, y]) => shown(this.kind.display(x, y)));
    this.face.style.transform = overlay(w, h, [a, b, c, e]);
    // From behind, there is no display to see.
    this.face.style.visibility = (b[0] - a[0]) * (e[1] - a[1]) - (b[1] - a[1]) * (e[0] - a[0]) > 1 ? "" : "hidden";

    const tool = brush("device", SHADER, ["size", "turn", "kind", "dark", "faint", "lift"]);
    if (!tool) return;
    const { canvas, gl, at } = tool, [gw, gh] = [Math.round(pw * fine), Math.round(ph * fine)];
    if (canvas.width !== gw || canvas.height !== gh) [canvas.width, canvas.height] = [gw, gh];
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(at.size, canvas.width, canvas.height);
    gl.uniformMatrix3fv(at.turn, false, [cy, sp * sy, -cp * sy, 0, cp, sp, sy, -sp * cy, cp * cy]);
    gl.uniform1f(at.kind, this.kind.id);
    gl.uniform1f(at.lift, this.kind.lift);
    gl.uniform1f(at.dark, dark ? 1 : 0);
    gl.uniform1f(at.faint, this.faint ? .45 : 1);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    [this.body.width, this.body.height] = [pw, ph];
    const g = this.body.getContext("2d");
    g.imageSmoothingQuality = "high";
    g.drawImage(canvas, 0, 0, pw, ph);
  }
}
