"use strict";

/* The light at the bottom of every page. Colours of the app's gradients rise from the edge like flames in slow motion: they
   sway, flare up and sink, never twice in the same way. It is drawn very small and stretched, as it is soft anyway, and only
   while it can be seen. */
{
  const LIGHT = `
precision highp float;
uniform vec2 size;
uniform float time, wide; // how many times wider than high it is seen
uniform vec3 tones[5];

vec2 hash(vec2 p) {
  p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
  return fract(sin(p) * 43758.5453) * 2. - 1.;
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p), u = f * f * f * (f * (f * 6. - 15.) + 10.);
  return mix(mix(dot(hash(i), f), dot(hash(i + vec2(1, 0)), f - vec2(1, 0)), u.x),
    mix(dot(hash(i + vec2(0, 1)), f - vec2(0, 1)), dot(hash(i + 1.), f - 1.), u.x), u.y);
}

void main() {
  vec2 at = gl_FragCoord.xy / size;
  float x = at.x * wide, y = at.y;
  // Higher up it sways further.
  x += y * (.5 * noise(vec2(x * .8 + 3., time * .21 - y)) + .22 * noise(vec2(x * 2.3 - time * .13, time * .37 + 8. - y * 1.7)));
  // How high it reaches there: long swells, short tongues, and now and then a flare.
  float reach = .5 + .55 * noise(vec2(x * .62 - time * .07, time * .16)) + .3 * noise(vec2(x * 1.7 + time * .11, time * .31 + 20.));
  reach += .7 * smoothstep(.22, .62, noise(vec2(x * .9 + 40., time * .27)));
  float light = exp(-pow(y / max(.12, reach) * 1.75, 1.5)) * smoothstep(1., .55, y);
  light *= .8 + .75 * noise(vec2(x * 1.3 - time * .19, y * 1.4 - time * .23));
  // The colours lie side by side, and wander past each other.
  float which = 2. + 5.2 * noise(vec2(x * .42 + time * .045, y * .5 - time * .06)) + 2.2 * noise(vec2(x * 1.1 - time * .08, y * .8 + 60.));
  vec3 color = mix(tones[0], tones[1], smoothstep(0., 1., which));
  color = mix(color, tones[2], smoothstep(1., 2., which));
  color = mix(color, tones[3], smoothstep(2., 3., which));
  color = mix(color, tones[4], smoothstep(3., 4., which));
  light = clamp(light + (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) * .012, 0., .9); // words stand on it
  gl_FragColor = vec4(color * light, light);
}`;
  const TONES = { // dark enough for white words, light enough for black ones
    dark: ["#c2451f", "#b4690e", "#2c8a3f", "#1f7f95", "#5a52c4"],
    light: ["#ff9c6a", "#ffc75e", "#8fd98a", "#7cc6e0", "#b9b0ff"],
  };
  const SMALL = 5; // how many times smaller than it is seen

  const canvas = document.createElement("canvas");
  canvas.className = "glow";
  canvas.ariaHidden = "true";
  document.body.append(canvas);
  const gl = canvas.getContext("webgl", { antialias: false, powerPreference: "low-power" });
  const start = () => {
    const program = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }"], [gl.FRAGMENT_SHADER, LIGHT]]) {
      const shader = gl.createShader(kind);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return canvas.remove();
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(gl.getAttribLocation(program, "p"), 2, gl.FLOAT, false, 0, 0);
    const at = Object.fromEntries(["size", "time", "wide", "tones"].map((name) => [name, gl.getUniformLocation(program, name)]));
    let time = Math.random() * 500, seen = false, going = false, last = 0;

    const draw = () => {
      const size = [canvas.clientWidth, canvas.clientHeight].map((v) => Math.max(1, Math.round(v / SMALL)));
      if (canvas.width !== size[0] || canvas.height !== size[1]) [canvas.width, canvas.height] = size;
      gl.viewport(0, 0, ...size);
      gl.uniform2fv(at.size, size);
      gl.uniform1f(at.time, time);
      gl.uniform1f(at.wide, size[0] / size[1]);
      gl.uniform3fv(at.tones, TONES[isDark() ? "dark" : "light"].flatMap((c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255)));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    const frame = (now) => {
      time += Math.min(100, now - last) / 1000;
      last = now;
      draw();
      going = seen && !document.hidden && !still.matches;
      if (going) next();
    };
    const next = () => setTimeout(() => requestAnimationFrame(frame), 22); // about 30 times a second
    const go = () => {
      if (going || !seen) return;
      going = true;
      requestAnimationFrame(frame);
    };
    new IntersectionObserver((all) => { seen = all.at(-1).isIntersecting; go(); }).observe(canvas);
    new ResizeObserver(() => { if (seen) draw(); }).observe(canvas);
    for (const [on, what] of [[document, "visibilitychange"], [window, "look"], [still, "change"]]) on.addEventListener(what, go);
  };
  if (gl) start(); else canvas.remove();
}
