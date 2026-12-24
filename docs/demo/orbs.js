"use strict";

/* The balls of soft colour on the Sound page, one for each end of a route. They hold the colours of a computer's gradient,
   which drift all the time. While sound goes through, every drum, note and syllable pushes them about like thick glass
   moving over them, and makes them glow. A press does the same, from under the finger. Each scene has one too, which only drifts. The graphics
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
  violet: ["#ff9cec", "#b57cf2", "#7fb2ff", "#6a62d6", "#ffc3cc", "#4a34a6"],
  garnet: ["#d04a3d", "#7a3029", "#30191a", "#8f382f", "#cbc2ff", "#120d10"],
  aurora: ["#ffd26c", "#93c878", "#3dac6b", "#7bdabd", "#ccfff3", "#ea935d"],
  citrus: ["#ffc66c", "#ff942f", "#ef7a2c", "#4f9a3c", "#ffefc2", "#1f4a26"],
  pine: ["#6a9a87", "#336656", "#1f443b", "#49a37e", "#b2d1c2", "#0f231e"],
  offline: ["#e9ecef", "#dde1e5", "#cfd4da", "#c6ccd3", "#f8f9fa", "#a6aeb8"],
};
const PUSHES = 7; // how many sounds and presses can push at once

const ORB = `
precision highp float;
uniform float size, time, seed, loud;
uniform vec2 gone; // how far sounds have carried the colours
uniform vec3 tones[6];
uniform vec4 pushes[${PUSHES}]; // how far from its start, how far it reaches inwards and outwards, how strong
uniform vec2 starts[${PUSHES}]; // the middle for a sound, the finger for a press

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

  float slow = time * .3;

  // It starts as a thin swell around that point, which widens on its way out, loses its round shape and sinks.
  float uneven = noise(vec3(at * 1.25 + seed * 3., slow * 2.)) + .4 * noise(vec3(at * 2.6 - seed, slow * 3.));
  float high = 0.;
  vec2 steep = vec2(0.);
  for (int i = 0; i < ${PUSHES}; i++) {
    vec4 push = pushes[i];
    vec2 away = at - starts[i];
    float far = length(away), d = far + uneven * (push.z - .045) * 3. - push.x;
    d /= d > 0. ? push.z : push.y;
    float swell = push.w * exp(-d * d);
    high += swell * smoothstep(0., .14, far);
    steep -= swell * d * smoothstep(0., .5, far) * away / max(far, .001);
  }
  float calm = smoothstep(1.03, .84, r);
  high = 1. - exp(-high);
  steep *= min(1., .8 / max(length(steep), .001));

  // The colours lie in slanted patches that drift. A swell bends them like glass, and so does the edge of the ball.
  vec2 p = at * (.88 - .1 * loud + .16 * r * r + .3 * pow(r, 9.)) + steep * .5 * calm;
  p = vec2(.93 * p.x - .37 * p.y, .37 * p.x + .93 * p.y);
  vec2 far = p * vec2(.62, 1.02) + gone;
  vec2 q = vec2(noise(vec3(far + seed, slow)), noise(vec3(far + seed + 9.3, slow + 4.)));
  p += q * 1.05;
  if (high > .01) p += high * calm * .3 * vec2(noise(vec3(p * 2.1 + seed, slow * 2.)), noise(vec3(p * 2.1 - seed, slow * 2. + 5.))); // into streaks
  far = p * vec2(.68, 1.08) + gone;
  float down = clamp(.5 - .5 * (p.y + .5 * noise(vec3(far * 1.1 - seed, slow * 1.3 + 2.))), 0., 1.);
  vec3 color = mix(tones[0], tones[1], smoothstep(-.02, .34, down));
  color = mix(color, tones[2], smoothstep(.28, .66, down));
  color = mix(color, tones[3], smoothstep(.62, .98, down));
  float light = noise(vec3(far * .95 + seed * 2. + 3., slow * 1.2 + 7.)), shade = noise(vec3(far - seed + 15., slow * 1.1 + 1.));
  // Under a swell every colour turns into its next lighter one.
  float glow = high * calm + loud * .05;
  color = mix(color, tones[5], .9 * smoothstep(-.06, .52, shade - .14 * at.y - .04 - glow * .26));
  color = mix(color, tones[4], .95 * smoothstep(-.02, .5, light + .16 * at.x + .1 * at.y - .03 + glow * .08));
  float bright = dot(color, vec3(.3, .59, .11));
  color *= 1. + glow * (1. - bright) * (.25 + 1.3 * smoothstep(.3, .6, bright)); // and what is light flares up

  // Its edge catches the light on one side and falls into shade on the other.
  float edge = r * r * r * r, side = dot(at, vec2(-.55, .6)) + q.x * .5;
  color = mix(color, tones[4], edge * .5 * smoothstep(.1, 1., side));
  color = mix(color, tones[5], edge * .55 * smoothstep(.15, 1., -side));

  color += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) * .07; // a fine grain
  float inside = smoothstep(1., 1. - 3. / size, r);
  gl_FragColor = vec4(clamp(color, 0., 1.) * inside, inside);
}`;

const toneOf = (look) => ORBS[look].flatMap((c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255));

/** How strong a push still is: it comes up in a sixth of a second and sinks slowly. */
const strength = ({ hit, age }) => hit.force * Math.min(1, age / .17) * Math.exp(-Math.max(0, age - .2) / .55);

class Orb {
  static all = [];
  static going = false;
  static quick = false;
  static asleep = false; // the website says so once its window with the app is out of sight

  canvas = el("canvas", { ariaHidden: "true" });
  node = el("div", { className: "orb" }, this.canvas);
  time = Math.random() * 60; // where the colours have drifted to
  speed = 1;
  loud = 0;
  gone = [0, 0]; // how far sounds have carried them
  pushes = []; // the sounds and presses that move it now
  heard = 0; // when the latest of them was
  sound = null; // what goes through it, a Sound, while it does

  /** behind is how many milliseconds later than the other end of the route it moves. */
  constructor(seed, behind = 0) {
    this.seed = seed;
    this.behind = behind;
    Orb.all.push(this);
    this.sized = new ResizeObserver(() => {
      this.draw();
      Orb.go();
    });
    this.sized.observe(this.node);
  }

  /** What it was for is gone. */
  remove() {
    this.sized.disconnect();
    this.node.remove();
    Orb.all = Orb.all.filter((orb) => orb !== this);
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

  /** A finger or the mouse goes down there. Next to it counts as its nearest edge. */
  press({ clientX, clientY }) {
    const { left, top, width } = this.node.getBoundingClientRect();
    if (still.matches || !width) return;
    const x = (2 * (clientX - left)) / width - 1, y = 1 - (2 * (clientY - top)) / width, far = Math.max(1, Math.hypot(x, y) / .85);
    this.pushes.push({ hit: { force: 1 }, age: 0, from: .04, way: Math.random() * 2 * Math.PI, start: [x / far, y / far] });
    Orb.go();
  }

  /** Move on by that many milliseconds. */
  step(passed) {
    const now = performance.now() - this.behind;
    for (const hit of this.sound?.hits || []) {
      if (hit.at > this.heard && hit.at <= now) {
        this.heard = hit.at;
        // Low sounds start near the middle, high ones further out.
        this.pushes.push({ hit, age: 0, from: .24 + .44 * hit.high, way: Math.random() * 2 * Math.PI });
      }
    }
    for (const push of this.pushes) {
      push.age += passed / 1000;
      const far = (strength(push) * .45 * passed) / 1000;
      this.gone = [this.gone[0] + Math.cos(push.way) * far, this.gone[1] + Math.sin(push.way) * far];
    }
    this.pushes = this.pushes.filter((push) => push.age < 2.6).slice(-PUSHES);
    this.loud += ((this.sound?.level || 0) - this.loud) * (1 - Math.exp(-passed / 250));
    // A sound takes the colours along, so they do not go back to where they were.
    const goal = 1 + this.loud * .4 + this.pushes.reduce((sum, push) => sum + strength(push), 0) * .5;
    this.speed += (goal - this.speed) * (1 - Math.exp(-passed / 120));
    this.time += (this.speed * passed) / 1000;
    if (this.melt < 1) {
      this.melt = Math.min(1, this.melt + passed / 700);
      const far = this.melt * this.melt * (3 - 2 * this.melt);
      this.tones = this.goal.map((v, i) => this.from[i] + (v - this.from[i]) * far);
    }
    this.draw();
  }

  /** Whether it moves quickly now, rather than just drift. */
  get lively() { return this.sound || this.melt < 1 || this.pushes.length > 0; }

  draw() {
    const side = Math.round(this.canvas.clientWidth * Math.min(2, devicePixelRatio || 1));
    const tool = side && this.tones && brush("orb", ORB, ["size", "time", "seed", "loud", "gone", "tones", "pushes", "starts"]);
    if (!tool) return;
    const { canvas, gl, at } = tool;
    if (canvas.width !== side || canvas.height !== side) canvas.width = canvas.height = side;
    gl.viewport(0, 0, side, side);
    gl.uniform1f(at.size, side);
    gl.uniform1f(at.time, this.time);
    gl.uniform1f(at.seed, this.seed);
    gl.uniform1f(at.loud, this.loud);
    gl.uniform2fv(at.gone, this.gone);
    gl.uniform3fv(at.tones, this.tones);
    const pushes = new Float32Array(PUSHES * 4).fill(1);
    for (let i = 0; i < PUSHES; i++) {
      const push = this.pushes[i], wide = push ? 1 - Math.exp(-push.age / .5) : 0;
      if (push) pushes.set([push.from + (.3 + .45 * push.hit.force) * wide, .07 + .44 * wide, .045 + .15 * wide], i * 4);
      pushes[i * 4 + 3] = push ? strength(push) : 0;
    }
    gl.uniform4fv(at.pushes, pushes);
    gl.uniform2fv(at.starts, Array.from({ length: PUSHES }, (_, i) => this.pushes[i]?.start || [0, 0]).flat());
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
