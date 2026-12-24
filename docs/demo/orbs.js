"use strict";

/* The balls of soft colour on the Sound page, one for each end of a route. They hold the colours of a computer's gradient,
   which drift all the time. While sound goes through, its beats run outwards over them like rings on water. The graphics
   card draws them, and only while someone can see them. Where it cannot, the plain gradient underneath shows. */

const ORBS = { // from top to bottom, then its light and its shade
  green: ["#f0c488", "#86d55a", "#27a43a", "#3dbb86", "#ecfab4", "#06482c"],
  ember: ["#c0cfdd", "#ff9c55", "#f54e14", "#ff8a38", "#ffe2bd", "#7d1206"],
  pink: ["#f8dde7", "#ff93bb", "#ee2a72", "#f867a4", "#fff0f5", "#6f0d4b"],
  amber: ["#d6dcd8", "#f0ad5a", "#e5b718", "#f6cf4e", "#fff6d6", "#8a4a0c"],
  sunset: ["#e2c6b6", "#f07c48", "#6d98b8", "#456c92", "#ffe3cf", "#1d3757"],
  teal: ["#cde0f5", "#58aac8", "#2c7f90", "#4d90b8", "#ecf7ff", "#07303f"],
  coral: ["#dbe9f3", "#ffb077", "#f0554a", "#ee4f6d", "#fff3e6", "#7f173a"],
  meadow: ["#f5f8ee", "#8fba6a", "#b9da74", "#5f946c", "#fdffec", "#1b4a35"],
  lagoon: ["#8fcbdc", "#4f9a62", "#3c8fd0", "#1d66b4", "#d6f3ff", "#24500f"],
  dusk: ["#a85f78", "#e0605a", "#8a8fa8", "#f0603a", "#ffb27a", "#8e2436"],
  graphite: ["#c4c6c8", "#8b8e92", "#3a3c40", "#5d6065", "#eceef0", "#121315"],
  violet: ["#f79de6", "#c78cf0", "#8fa6ff", "#7b74dc", "#ffbdd2", "#573c9e"],
  garnet: ["#d04a3d", "#7a3029", "#30191a", "#8f382f", "#cbc2ff", "#120d10"],
  aurora: ["#ffd26c", "#93c878", "#3dac6b", "#7bdabd", "#ccfff3", "#ea935d"],
  citrus: ["#ffc66c", "#ff942f", "#ef7a2c", "#4f9a3c", "#ffefc2", "#1f4a26"],
  pine: ["#6a9a87", "#336656", "#1f443b", "#49a37e", "#b2d1c2", "#0f231e"],
  offline: ["#e9ecef", "#dde1e5", "#cfd4da", "#c6ccd3", "#f8f9fa", "#a6aeb8"],
};
const BEATS = 18; // how many beats fit between the middle and the edge
const BEAT = 65; // milliseconds from one to the next

const ORB = `
precision highp float;
uniform float size, time, seed, since;
uniform vec3 tones[6];
uniform float beats[${BEATS}]; // the latest first

vec3 hash(vec3 p) {
  p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
  return fract(sin(p) * 43758.5453) * 2. - 1.;
}
float corner(vec3 i, vec3 f, vec3 at) { return dot(hash(i + at), f - at); }
float noise(vec3 p) {
  vec3 i = floor(p), f = fract(p), u = f * f * f * (f * (f * 6. - 15.) + 10.);
  return mix(
    mix(mix(corner(i, f, vec3(0, 0, 0)), corner(i, f, vec3(1, 0, 0)), u.x), mix(corner(i, f, vec3(0, 1, 0)), corner(i, f, vec3(1, 1, 0)), u.x), u.y),
    mix(mix(corner(i, f, vec3(0, 0, 1)), corner(i, f, vec3(1, 0, 1)), u.x), mix(corner(i, f, vec3(0, 1, 1)), corner(i, f, vec3(1, 1, 1)), u.x), u.y), u.z);
}

void main() {
  vec2 at = (gl_FragCoord.xy / size - .5) * 2.;
  float r = length(at);
  if (r > 1.02) { gl_FragColor = vec4(0.); return; }
  vec2 away = at / max(r, .001);

  // A beat runs outwards as a wave: further from the middle is longer ago.
  float x = r * ${BEATS - 4}. + 1. - since, high = 0., steep = 0.;
  for (int i = 0; i < ${BEATS}; i++) {
    float d = x - float(i), e = beats[i] * exp(-d * d * .42);
    high += e;
    steep -= e * d;
  }
  float calm = smoothstep(.04, .3, r) * smoothstep(1., .7, r);

  // The colours lie in slanted patches that drift. A wave bends them like glass, and so does the edge of the ball.
  vec2 p = at * (.88 + .16 * r * r + .3 * pow(r, 9.)) + away * (steep * .17 - high * .07) * calm;
  float slow = time * .3;
  p = vec2(.93 * p.x - .37 * p.y, .37 * p.x + .93 * p.y);
  vec2 far = p * vec2(.62, 1.02);
  vec2 q = vec2(noise(vec3(far + seed, slow)), noise(vec3(far + seed + 9.3, slow + 4.)));
  p += q * 1.05;
  far = p * vec2(.68, 1.08);
  float down = clamp(.5 - .5 * (p.y + .5 * noise(vec3(far * 1.1 - seed, slow * 1.3 + 2.))), 0., 1.);
  vec3 color = mix(tones[0], tones[1], smoothstep(-.02, .34, down));
  color = mix(color, tones[2], smoothstep(.28, .66, down));
  color = mix(color, tones[3], smoothstep(.62, .98, down));
  float light = noise(vec3(far * .95 + seed * 2. + 3., slow * 1.2 + 7.)), shade = noise(vec3(far - seed + 15., slow * 1.1 + 1.));
  color = mix(color, tones[5], .9 * smoothstep(-.06, .52, shade - .14 * at.y - .04));
  color = mix(color, tones[4], .95 * smoothstep(-.02, .5, light + .16 * at.x + .1 * at.y - .03));

  // Its edge catches the light on one side and falls into shade on the other.
  float edge = r * r * r * r, side = dot(at, vec2(-.55, .6)) + q.x * .5;
  color = mix(color, tones[4], edge * .5 * smoothstep(.1, 1., side));
  color = mix(color, tones[5], edge * .55 * smoothstep(.15, 1., -side));

  // A wave shines where it faces the light.
  float facing = smoothstep(-.1, .95, dot(away, vec2(.8, .35)) + q.y * 1.6 + q.x * .8);
  color = mix(color, tones[4], pow(min(high, 1.), 1.5) * calm * (.06 + .94 * facing) * .8);
  color = mix(color, tones[5], clamp(-steep, 0., 1.) * calm * .1 * (1. - facing));

  color += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) * .07; // a fine grain
  float inside = smoothstep(1., 1. - 3. / size, r);
  gl_FragColor = vec4(clamp(color, 0., 1.) * inside, inside);
}`;

const toneOf = (look) => ORBS[look].flatMap((c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255));

class Orb {
  static all = [];
  static going = false;
  static quick = false;
  static asleep = false; // the website says so once its window with the app is out of sight

  canvas = el("canvas", { ariaHidden: "true" });
  node = el("div", { className: "orb" }, this.canvas);
  time = Math.random() * 60; // where the colours have drifted to
  speed = 1;
  beats = []; // from the latest to the oldest; more than fit are kept for one that is behind
  since = 0;
  sound = null; // what goes through it, a Sound, while it does

  /** behind is how many beats later than the other end of the route it moves. */
  constructor(seed, behind = 0) {
    this.seed = seed;
    this.behind = behind;
    this.beats = new Array(BEATS + behind).fill(0);
    Orb.all.push(this);
    new ResizeObserver(() => {
      this.draw();
      Orb.go();
    }).observe(this.node);
  }

  wear(look, sound) {
    this.sound = sound;
    if (look !== this.look) {
      this.node.className = "orb aura " + look;
      this.goal = toneOf(look);
      this.from = this.look && !still.matches ? this.tones : this.goal;
      this.tones = this.from;
      this.melt = this.look && !still.matches ? 0 : 1;
      this.look = look;
      this.draw();
    }
    Orb.go();
  }

  /** Move on by that many milliseconds. */
  step(passed) {
    const goal = this.sound ? 1 + this.sound.level * .6 : 1;
    this.speed += (goal - this.speed) * (1 - Math.exp(-passed / 300));
    this.time += (this.speed * passed) / 1000;
    this.since += passed / BEAT;
    for (; this.since >= 1; this.since--) {
      this.beats.pop();
      this.beats.unshift(this.sound?.beat || 0);
    }
    if (this.melt < 1) {
      this.melt = Math.min(1, this.melt + passed / 700);
      const far = this.melt * this.melt * (3 - 2 * this.melt);
      this.tones = this.goal.map((v, i) => this.from[i] + (v - this.from[i]) * far);
    }
    this.draw();
  }

  /** Whether it moves quickly now, rather than just drift. */
  get lively() { return this.sound || this.melt < 1 || this.beats.some((b) => b > .01); }

  draw() {
    const side = Math.round(this.canvas.clientWidth * Math.min(2, devicePixelRatio || 1));
    const tool = side && this.tones && brush("orb", ORB, ["size", "time", "seed", "since", "tones", "beats"]);
    if (!tool) return;
    const { canvas, gl, at } = tool;
    if (canvas.width !== side || canvas.height !== side) canvas.width = canvas.height = side;
    gl.viewport(0, 0, side, side);
    gl.uniform1f(at.size, side);
    gl.uniform1f(at.time, this.time);
    gl.uniform1f(at.seed, this.seed);
    gl.uniform1f(at.since, this.since);
    gl.uniform3fv(at.tones, this.tones);
    gl.uniform1fv(at.beats, this.beats.slice(this.behind));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (this.canvas.width !== side || this.canvas.height !== side) this.canvas.width = this.canvas.height = side; // it starts as 300 by 150
    const g = this.canvas.getContext("2d");
    g.globalCompositeOperation = "copy";
    g.drawImage(canvas, 0, 0);
    this.node.classList.add("drawn"); // so nothing of the plain gradient shows around it
  }

  /** Those that can be seen, unless nothing is to move. */
  static get moving() { return document.hidden || Orb.asleep || still.matches ? [] : Orb.all.filter((orb) => orb.canvas.clientWidth); }

  /** Move them for as long as that is so: 30 times a second, or 20 while they only drift. */
  static go() {
    if (Orb.going || !Orb.moving.length) return;
    Orb.going = true;
    let last = performance.now();
    const frame = (time) => {
      const passed = time - last;
      if (passed >= (Orb.quick ? 30 : 47)) {
        last = time;
        const moving = Orb.moving;
        for (const orb of moving) orb.step(Math.min(passed, 100));
        Orb.quick = moving.some((orb) => orb.lively);
        Orb.going = moving.length > 0;
      }
      if (Orb.going) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }
}
document.addEventListener("visibilitychange", () => Orb.go());
