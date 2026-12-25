"use strict";
/* The padlock beside "What you share stays on your network". It is worked out point by point on the graphics chip, so it can be
   turned: it looks towards the mouse, and shuts when it comes into view. It is only drawn while it moves, and made shortly before
   it can be seen, so that the page opens faster. */

function padlock() {
  const canvas = document.getElementById("lock"), part = canvas.closest(".private"), box = canvas.parentElement;
  const gl = canvas.getContext("webgl", { alpha: true, antialias: false, powerPreference: "low-power" });
  const SHAPE = `
precision highp float;
uniform vec2 size, turn;  // of the picture; to the side and up
uniform float swing, lift; // how far open the bow is
uniform float dark;

float rounded(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return min(max(q.x, q.y), 0.) + length(max(q, 0.)) - r; }
float body(vec3 p) {
  p.y += .55;
  vec2 q = vec2(rounded(p.xy, vec2(1.42, 1.08), .48), abs(p.z) - .3);
  return min(max(q.x, q.y), 0.) + length(max(q, 0.)) - .2;
}
float bow(vec3 p) {
  p.y -= lift;
  p.x += .86; // it swings about its left leg
  float c = cos(swing), s = sin(swing);
  p.xz = vec2(c * p.x - s * p.z, s * p.x + c * p.z);
  p.x -= .86;
  float end = p.x < 0. ? -.7 : .35;
  float d = length(vec2(length(vec2(p.x, max(p.y - 1.25, 0.))) - .86, p.z)) - .25;
  return max(d, end - p.y);
}
float scene(vec3 p) { return min(body(p), bow(p)); }
vec3 slope(vec3 p) {
  vec2 e = vec2(.004, -.004);
  return normalize(e.xyy * scene(p + e.xyy) + e.yyx * scene(p + e.yyx) + e.yxy * scene(p + e.yxy) + e.xxx * scene(p + e.xxx));
}
float light(vec3 n, vec3 at, float wide) { return smoothstep(1. - wide, 1., dot(n, normalize(at))); }
void main() {
  vec2 at = (gl_FragCoord.xy - .5 * size) / size.x;
  vec3 eye = vec3(0., .55, 11.5), way = normalize(vec3(at * .46, -1.));
  float a = cos(turn.x), b = sin(turn.x), c = cos(turn.y), d = sin(turn.y);
  mat3 facing = mat3(a, 0., b, 0., 1., 0., -b, 0., a) * mat3(1., 0., 0., 0., c, -d, 0., d, c);
  vec3 from = facing * eye, to = facing * way;
  float along = dot(vec3(0., .5, 0.) - from, to);
  if (length(from + to * along - vec3(0., .5, 0.)) > 3.2) { gl_FragColor = vec4(0.); return; } // passes it by
  float far = 8., gap, off = 9., edge = 8., point = .46 / size.x; // how many points it passes by, and where
  for (int i = 0; i < 120; i++) {
    gap = scene(from + to * far);
    if (gap / (far * point) < off) { off = gap / (far * point); edge = far; }
    if (gap < .0008 || far > 15.) break;
    far += gap * .95;
  }
  float full = clamp(1.25 - off, 0., 1.); // soft where it ends
  if (full == 0.) { gl_FragColor = vec4(0.); return; }
  vec3 p = from + to * edge, local = slope(p), n = local * facing, r = reflect(way, n);
  // What is close to something else gets less light.
  float open = 1.;
  for (int i = 1; i < 5; i++) { float k = .09 * float(i); open -= (k - scene(p + local * k)) * .9 / float(i); }
  open = clamp(open, .25, 1.);
  vec3 colour = mix(vec3(.215, .237, .255), vec3(.225, .25, .27), dark);
  colour *= .62 + .75 * max(0., dot(n, normalize(vec3(-.55, .75, .6)))) + .22 * n.y + .1 * p.y;
  colour += vec3(.36, .39, .41) * light(r, vec3(-.35, 1., .55), .34) * .62;      // a wide window above
  colour += vec3(.50, .575, .61) * light(r, vec3(1., .25, -.35), .5) * .6;       // a pale one on the right, a little behind
  colour += vec3(.30, .36, .40) * pow(1. - max(0., dot(n, -way)), 3.5) * .55;
  colour *= open;
  colour += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) / 128.; // so that no bands show
  gl_FragColor = vec4(colour * full, full);
}`;
  const made = gl && (() => {
    const program = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }"], [gl.FRAGMENT_SHADER, SHAPE]]) {
      const shader = gl.createShader(kind);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(program, "p");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    return Object.fromEntries(["size", "turn", "swing", "lift", "dark"].map((name) => [name, gl.getUniformLocation(program, name)]));
  })();

  if (!made) box.classList.add("bare"); // the tags alone
  else {
    const REST = [-.52, .1], aim = [...REST], now = [...REST];
    const soft = (v) => { v = Math.min(1, Math.max(0, v)); return v * v * (3 - 2 * v); };
    let shut = still.matches ? 1 : 0, began = 0, going = false, seen = false;
    const draw = () => {
      if (!canvas.clientWidth) return;
      const scale = Math.min(devicePixelRatio > 1 ? 2 : 1.5, 1250 / canvas.clientWidth), w = Math.round(canvas.clientWidth * scale), h = Math.round(canvas.clientHeight * scale);
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      gl.viewport(0, 0, w, h);
      gl.uniform2f(made.size, w, h);
      gl.uniform2f(made.turn, ...now);
      gl.uniform1f(made.swing, .85 * (1 - soft(shut / .55)));
      gl.uniform1f(made.lift, .62 * (1 - soft((shut - .5) / .5) ** 2)); // falls into place
      gl.uniform1f(made.dark, document.documentElement.dataset.theme === "dark" ? 1 : 0);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    const frame = (time) => {
      if (began) shut = Math.max(0, Math.min(1, (time - began) / 1100));
      if (shut === 1) began = 0;
      let left = 0;
      for (const i of [0, 1]) { now[i] += (aim[i] - now[i]) * .09; left += Math.abs(aim[i] - now[i]); }
      draw();
      going = seen && (began > 0 || left > .0015);
      if (going) requestAnimationFrame(frame);
    };
    const go = () => { if (!going && seen) { going = true; requestAnimationFrame(frame); } };
    new ResizeObserver(draw).observe(canvas);
    addEventListener("look", draw);
    new IntersectionObserver((all) => {
      seen = all.at(-1).isIntersecting;
      if (seen && shut === 0 && !began) began = performance.now() + 500; // once the tags have come
      if (!still.matches) go();
    }, { threshold: .45 }).observe(box);
    part.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || still.matches) return;
      const { left, top, width, height } = canvas.getBoundingClientRect();
      aim[0] = REST[0] - within((e.clientX - left) / width - .5, -1, 1) * .5;
      aim[1] = REST[1] + within((e.clientY - top) / height - .5, -.6, .6) * .34;
      go();
    });
    // There is no mouse on a phone, so scrolling turns it.
    addEventListener("scroll", () => {
      if (!seen || !narrow.matches || still.matches) return;
      const { top, height } = canvas.getBoundingClientRect();
      aim[0] = REST[0] + within((top + height / 2) / innerHeight - .5, -.5, .5) * 1.1;
      go();
    }, { passive: true });
    part.addEventListener("pointerleave", () => { [aim[0], aim[1]] = REST; go(); });
  }
}
new IntersectionObserver((all, watch) => {
  if (!all.at(-1).isIntersecting) return;
  watch.disconnect();
  padlock();
}, { rootMargin: "99999px 0px 100% 0px" }).observe(document.getElementById("lock").parentElement);
