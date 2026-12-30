// Interactive viewer: camera, controls, progressive accumulation, tone mapping.
import { traceRay, validate } from "./reference.js";

const $ = (id) => document.getElementById(id);
const fail = (m) => { $("err").textContent = m; $("err").hidden = false; throw new Error(m); };
const cfg = await fetch("config.json").then((r) => r.json()).catch(() => fail("config.json tidak terbaca. Jalankan lewat web/server.py."));
const fragSrc = await fetch("blackhole.frag").then((r) => r.text());

const canvas = $("c");
const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
if (!gl) fail("Browser ini tidak mendukung WebGL2.");
if (!gl.getExtension("EXT_color_buffer_float")) fail("GPU ini tidak mendukung render ke tekstur float.");
gl.getExtension("OES_texture_float_linear");
canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); $("err").textContent = "Koneksi ke GPU terputus. Muat ulang halaman."; $("err").hidden = false; });

// ---------------------------------------------------------------- programs
const VS = `#version 300 es
void main(){ vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2. - 1., 0, 1); }`;
const H = `#version 300 es
precision highp float; out vec4 o; uniform sampler2D a, b; uniform vec2 px; uniform float k; uniform vec2 dir;`;
function program(fs) {
  const p = gl.createProgram();
  for (const [t, s] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, fs]]) {
    const sh = gl.createShader(t);
    gl.shaderSource(sh, s); gl.compileShader(sh); gl.attachShader(p, sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) fail("Shader gagal dikompilasi:\n" + gl.getShaderInfoLog(sh));
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) fail("Shader gagal ditautkan:\n" + gl.getProgramInfoLog(p));
  const u = {};
  for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
    const n = gl.getActiveUniform(p, i).name;
    u[n] = gl.getUniformLocation(p, n);
  }
  return { p, u };
}
const trace = program(fragSrc);
const blend = program(H + `void main(){ ivec2 c = ivec2(gl_FragCoord.xy); o = mix(texelFetch(b, c, 0), texelFetch(a, c, 0), k); }`);
const down = program(H + `void main(){ vec2 t = gl_FragCoord.xy * px; vec3 s = vec3(0);
  for (int i = 0; i < 4; i++) s += texture(a, t + (vec2(i & 1, i >> 1) - .5) * dir).rgb;
  s *= .25; float l = max(s.r, max(s.g, s.b)); o = vec4(k > 0. ? s * smoothstep(k * .5, k * 1.5, l) : s, 1); }`);
const blur = program(H + `void main(){ vec2 t = gl_FragCoord.xy * px; vec3 s = texture(a, t).rgb * .2270; 
  s += (texture(a, t + dir * 1.3846).rgb + texture(a, t - dir * 1.3846).rgb) * .3162;
  s += (texture(a, t + dir * 3.2308).rgb + texture(a, t - dir * 3.2308).rgb) * .0703; o = vec4(s, 1); }`);
// AgX: polynomial fit of Blender's view transform (B. Wrensch), so the page
// looks close to, but not identical with, the Cycles frames.
const tone = program(H + `uniform sampler2D b1, b2, b3; uniform bool plain;
vec3 agx(vec3 c){
  c = mat3(.842479062253094,.0423282422610123,.0423756549057051,.0784335999999992,.878468636469772,.0784336,.0792237451477643,.0791661274605434,.879142973793104) * c;
  c = clamp((log2(max(c, 1e-10)) + 12.47393) / 16.5, 0., 1.);
  vec3 x2 = c * c, x4 = x2 * x2;
  c = 15.5 * x4 * x2 - 40.14 * x4 * c + 31.96 * x4 - 6.868 * x2 * c + .4298 * x2 + .1191 * c - .00232;
  c = pow(max(c, 0.), vec3(1.18));
  c = mix(vec3(dot(c, vec3(.2126,.7152,.0722))), c, 1.12);
  c = mat3(1.19687900512017,-.0528968517574562,-.0529716355144438,-.0980208811401368,1.15190312990417,-.0980434501171241,-.0990297440797205,-.0989611768448433,1.15107367264116) * c;
  return clamp(c, 0., 1.);
}
void main(){ vec2 t = gl_FragCoord.xy * px; vec3 c = texture(a, t).rgb;
  if (!plain) c = agx(c + k * (texture(b1, t).rgb + texture(b2, t).rgb + texture(b3, t).rgb));
  else c = pow(clamp(c, 0., 1.), vec3(1. / 2.2));
  c += (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715)))) - .5) / 255.;
  o = vec4(c, 1); }`);
gl.bindVertexArray(gl.createVertexArray());

function target(w, h, fmt = gl.RGBA16F) {
  const tex = gl.createTexture(), fb = gl.createFramebuffer();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texStorage2D(gl.TEXTURE_2D, 1, fmt, w, h);
  const f = fmt === gl.RGBA32F ? gl.NEAREST : gl.LINEAR;
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, f);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, f);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
  return { tex, fb, w, h };
}
const free = (t) => { gl.deleteTexture(t.tex); gl.deleteFramebuffer(t.fb); };
function draw(prog, dst, tex = {}, set = {}) {
  gl.useProgram(prog.p);
  gl.bindFramebuffer(gl.FRAMEBUFFER, dst ? dst.fb : null);
  const w = dst ? dst.w : canvas.width, h = dst ? dst.h : canvas.height;
  gl.viewport(0, 0, w, h);
  let i = 0;
  for (const [n, t] of Object.entries(tex)) {
    gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t.tex); gl.uniform1i(prog.u[n], i++);
  }
  gl.uniform2f(prog.u.px, 1 / w, 1 / h);
  for (const [n, v] of Object.entries(set)) Array.isArray(v) ? gl.uniform2fv(prog.u[n], v) : gl.uniform1f(prog.u[n], v);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
}

// ------------------------------------------------------------------- state
const D = cfg.disk;
const defaults = {
  dist: 88, elev: 6, azim: -20, panX: 0, panY: 0, fov: 24, speed: cfg.time.time_scale_m_per_second,
  rout: D.r_outer, gain: D.emission_gain, turb: D.turbulence_strength, tau: D.optical_depth, kelvin: D.display_peak_temperature_K,
  stars: 1, nebula: 1, bloom: 1, doppler: 1, redshift: 1, higher: 1, view: 0, quality: 0, spin: 0,
};
const S = { ...defaults };          // what the user asked for
const eye = { ...defaults };        // eased camera actually drawn
const camKeys = ["dist", "elev", "azim", "panX", "panY", "fov"];
let playing = true, time = 0, samples = 0, dragging = false, dirty = true;

const fmt = (n, d = 0) => n.toLocaleString("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d });
const sliders = {
  "g-cam": [["dist", "Jarak kamera", 10, 200, .5, (v) => fmt(v) + " m"], ["elev", "Elevasi", -89, 89, .1, (v) => fmt(v, 1) + "°"],
            ["azim", "Azimut", -180, 180, .5, (v) => fmt(v) + "°"], ["fov", "Sudut pandang", 8, 90, .5, (v) => fmt(v) + "°"]],
  "g-time": [["speed", "Kecepatan waktu", 0, 60, .5, (v) => fmt(v, 1) + " m/detik"]],
  "g-disk": [["rout", "Radius luar", 10, 80, 1, (v) => fmt(v) + " m"], ["gain", "Kecerahan", .1, 6, .05, (v) => fmt(v, 2)],
             ["tau", "Kepadatan", .05, 4, .05, (v) => fmt(v, 2)], ["turb", "Turbulensi", 0, 1.8, .05, (v) => fmt(v, 2)],
             ["kelvin", "Suhu warna puncak", 2500, 14000, 100, (v) => fmt(v) + " K"]],
  "g-sky": [["stars", "Bintang", 0, 4, .05, (v) => fmt(v, 2)], ["nebula", "Nebula", 0, 6, .1, (v) => fmt(v, 1)], ["bloom", "Bloom", 0, 4, .1, (v) => fmt(v, 1)]],
};
const ui = {};
for (const [box, list] of Object.entries(sliders)) for (const [k, name, min, max, step, show] of list) {
  const l = document.createElement("label"), o = document.createElement("output"), r = document.createElement("input");
  l.className = "s"; r.type = "range"; Object.assign(r, { min, max, step, id: "s-" + k });
  l.append(name, o, r); $(box).append(l);
  r.oninput = () => { S[k] = +r.value; o.textContent = show(S[k]); touch(); };
  ui[k] = () => { r.value = S[k]; o.textContent = show(S[k]); };
}
const checks = ["doppler", "redshift", "higher", "spin"];
const legends = ["", "Biru: g > 1, mendekat. Putih: g = 1. Merah: g < 1, menjauh atau dekat horizon.",
  "Oranye: citra langsung. Biru: citra kedua. Putih: photon ring. Garis menandai radius."];
for (const k of checks) $(k).onchange = () => { S[k] = +$(k).checked; touch(); };
$("view").onchange = () => { S.view = +$("view").value; $("legend").textContent = legends[S.view]; touch(); };
$("quality").onchange = () => { S.quality = +$("quality").value; auto = ceiling = 1; good = slow = hold = 0; trial = null; touch(); };
function syncUI() {
  for (const f of Object.values(ui)) f();
  for (const k of checks) $(k).checked = !!S[k];
  $("view").value = S.view; $("quality").value = S.quality; $("legend").textContent = legends[S.view];
}
const touch = () => { dirty = true; };
const views = { Sinematik: { elev: 4, dist: 74, fov: 28 }, Miring: { elev: 25, dist: 100, fov: 28 }, Atas: { elev: 88, dist: 120, fov: 34 } };
for (const [n, v] of Object.entries(views)) {
  const b = document.createElement("button");
  b.textContent = n; b.onclick = () => { Object.assign(S, v, { panX: 0, panY: 0 }); syncUI(); touch(); };
  $("views").append(b);
}
const setPlay = (p) => { playing = p; $("play").textContent = p ? "Jeda" : "Putar"; touch(); };
$("play").onclick = () => setPlay(!playing);
$("reset").onclick = () => { Object.assign(S, defaults); time = 0; setPlay(true); syncUI(); };
$("close").onclick = () => { $("panel").hidden = true; $("open").hidden = false; $("open").focus(); };
$("open").onclick = () => { $("panel").hidden = false; $("open").hidden = true; $("close").focus(); };

// ------------------------------------------------------------- interaction
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const wrap = (a) => ((a + 180) % 360 + 360) % 360 - 180;
function orbit(dx, dy) {
  S.azim = wrap(S.azim - dx); S.elev = clamp(S.elev + dy, -89, 89); syncUI(); touch();
}
const zoom = (f) => { S.dist = clamp(S.dist * f, 10, 200); syncUI(); touch(); };
const pan = (dx, dy) => { S.panX = clamp(S.panX + dx, -2, 2); S.panY = clamp(S.panY + dy, -1.5, 1.5); touch(); };
const ptr = new Map();
let pinch = 0, mouse = null;
canvas.oncontextmenu = (e) => e.preventDefault();
canvas.onpointerdown = (e) => {
  canvas.setPointerCapture(e.pointerId);
  ptr.set(e.pointerId, { x: e.clientX, y: e.clientY, pan: e.button === 2 || e.shiftKey });
  dragging = true; canvas.classList.add("drag"); pinch = 0;
};
canvas.onpointermove = (e) => {
  mouse = { x: e.clientX, y: e.clientY };
  const p = ptr.get(e.pointerId);
  if (!p) return;
  const dx = e.clientX - p.x, dy = e.clientY - p.y, h = innerHeight;
  p.x = e.clientX; p.y = e.clientY;
  if (ptr.size === 2) {
    const [a, b] = [...ptr.values()], d = Math.hypot(a.x - b.x, a.y - b.y);
    if (pinch) zoom(pinch / d);
    pinch = d; pan(dx / h, -dy / h);
  } else if (p.pan) pan(2 * dx / h, -2 * dy / h);
  else orbit(dx * .25, dy * .18);
};
canvas.onpointerup = canvas.onpointercancel = (e) => {
  ptr.delete(e.pointerId); pinch = 0;
  if (!ptr.size) { dragging = false; canvas.classList.remove("drag"); }
};
canvas.onpointerleave = () => { if (!ptr.size) mouse = null; };
canvas.addEventListener("wheel", (e) => { e.preventDefault(); zoom(Math.exp(clamp(e.deltaY * (e.deltaMode ? 20 : 1), -200, 200) * .0012)); }, { passive: false });
canvas.ondblclick = () => { S.panX = S.panY = 0; touch(); };
addEventListener("keydown", (e) => {
  if (/^(INPUT|SELECT|BUTTON)$/.test(e.target.tagName) || e.ctrlKey || e.altKey || e.metaKey) return;
  const a = { ArrowLeft: () => orbit(4, 0), ArrowRight: () => orbit(-4, 0), ArrowUp: () => orbit(0, 2), ArrowDown: () => orbit(0, -2),
    "+": () => zoom(.92), "=": () => zoom(.92), "-": () => zoom(1.08), " ": () => setPlay(!playing) }[e.key];
  if (a) { e.preventDefault(); a(); }
});

// --------------------------------------------------------------- rendering
const rad = Math.PI / 180;
function camera(c) {
  // Exactly in the disk plane every ray would graze it; stay a hair above.
  const el = (Math.abs(c.elev) < .05 ? .05 : c.elev) * rad, az = c.azim * rad;
  const ce = Math.cos(el), se = Math.sin(el), ca = Math.cos(az), sa = Math.sin(az);
  return { pos: [c.dist * ce * ca, c.dist * ce * sa, c.dist * se],
    basis: [-sa, ca, 0, -se * ca, -se * sa, ce, -ce * ca, -ce * sa, -se], tan: Math.tan(c.fov * rad / 2) };
}
function traceTo(dst, view, jitter, sample, c = eye) {
  const u = trace.u, k = camera(c);
  gl.useProgram(trace.p);
  const f = (n, v) => gl.uniform1f(u[n], v);
  gl.uniform2f(u.uRes, dst.w, dst.h); gl.uniform2f(u.uJitter, ...jitter); gl.uniform2f(u.uPan, c.panX, c.panY);
  gl.uniform3f(u.uCam, ...k.pos); gl.uniformMatrix3fv(u.uBasis, false, k.basis);
  f("uTanHalf", k.tan); f("uTime", time); f("uSample", sample);
  f("uRin", D.r_inner); f("uRout", S.rout); f("uTau", S.tau); f("uHeight", D.scale_height); f("uTurb", S.turb);
  f("uKnots", D.hotspot_strength); f("uLife", cfg.time.eddy_lifetime_m); f("uPre", cfg.time.pre_shear_m); f("uSeed", D.seed);
  f("uKelvin", S.kelvin); f("uTexp", D.display_temperature_exponent); f("uIexp", D.display_intensity_exponent); f("uGain", S.gain);
  f("uDoppler", S.doppler); f("uRedshift", S.redshift); f("uStars", S.stars); f("uNebula", S.nebula);
  f("uMaxDPhi", cfg.solver.max_dphi); f("uMaxDU", cfg.solver.max_du);
  gl.uniform1i(u.uMaxCross, S.higher ? cfg.solver.max_disk_crossings : 1); gl.uniform1i(u.uView, view);
  draw(trace, dst, view === 20 ? {} : { uSky: nebulaMap });
}
let nebulaMap = null;
{ const map = target(2048, 1024); gl.bindTexture(gl.TEXTURE_2D, null); traceTo(map, 20, [0, 0], -1); nebulaMap = map;
  gl.bindTexture(gl.TEXTURE_2D, map.tex); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT); }
let T = null, scale = 0;
function resize(s) {
  const dpr = Math.min(devicePixelRatio || 1, 1.5);
  const W = Math.max(2, Math.round(innerWidth * dpr)), Ht = Math.max(2, Math.round(innerHeight * dpr));
  if (T && canvas.width === W && canvas.height === Ht && s === scale) return;
  canvas.width = W; canvas.height = Ht; scale = s;
  if (T) Object.values(T).forEach(free);
  const w = Math.max(2, Math.round(W * s)), h = Math.max(2, Math.round(Ht * s));
  T = { cur: target(w, h), a: target(w, h), b: target(w, h) };
  for (const n of [1, 2, 3]) for (const c of "xy") T["g" + n + c] = target(Math.max(2, w >> (n * 2 - 1)), Math.max(2, h >> (n * 2 - 1)));
  samples = 0;
}
const halton = (i, b) => { let f = 1, r = 0; while (i) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; };

let auto = 1, ceiling = 1, slow = 0, good = 0, last = performance.now(), fps = 60, idle = 0, frameNo = 0;
let avg = 16, trial = null, hold = 0;
const levels = [1, .85, .7, .6, .5, .4];
function tune(ms) {      // automatic resolution: aim for 30 FPS or better
  avg += (Math.min(ms, 100) - avg) * .1;
  if (hold > 0) { hold--; return; }
  const i = levels.indexOf(auto);
  if (trial && ++trial.n > 40) {      // did the last drop actually help?
    if (avg > trial.ms * .93) { auto = trial.from; hold = 600; }   // no: not GPU-bound, undo
    trial = null; slow = good = 0;
    return;
  }
  if (trial) return;
  if (avg > 36) { slow++; good = 0; } else { slow = 0; good = avg < 20 ? good + 1 : 0; }
  if (slow > 15 && i < levels.length - 1) { trial = { from: auto, ms: avg, n: 0 }; auto = ceiling = levels[i + 1]; slow = 0; }
  else if (good > 240 && i > 0 && levels[i - 1] <= ceiling) { auto = levels[i - 1]; good = 0; }
  else if (good > 900) { ceiling = 1; good = 0; }   // the view may have become cheaper
}
function frame(now) {
  requestAnimationFrame(frame);
  const ms = now - last; last = now;
  if (ms > 400) return;                       // tab was hidden
  const dt = ms / 1000;
  fps += (1 / Math.max(dt, .001) - fps) * .05;
  if (S.spin && !dragging) { S.azim = wrap(S.azim + 6 * dt); ui.azim(); }
  let moving = false;
  const ease = 1 - Math.exp(-dt * 14);        // same feel at any frame rate
  for (const k of camKeys) {
    let d = S[k] - eye[k];
    if (k === "azim") d = wrap(d);
    if (Math.abs(d) > 1e-3 * (k.startsWith("pan") ? .1 : 1)) { eye[k] += d * ease; moving = true; } else eye[k] = S[k];
  }
  if (playing) time += S.speed * dt;
  const running = playing && S.speed > 0;
  const still = !moving && !dirty && !running;
  idle = still ? idle + ms : 0;
  if (!still) tune(ms);
  // Paused and untouched: refine at full resolution, then stop using the GPU.
  resize(S.quality || (idle > 250 ? 1 : auto));
  if (moving || dirty) samples = 0;
  dirty = false;
  if (still && samples >= 96) return hud();
  const n = ++frameNo, jitter = samples || !moving ? [halton(n % 64 + 1, 2) - .5, halton(n % 64 + 1, 3) - .5] : [0, 0];
  // Depth jitter only averages out on a still image; in motion it is grain.
  traceTo(T.cur, S.view, jitter, still ? n % 1024 : -1);
  // Still image: true average. Animation: short exponential average (AA).
  const k = samples === 0 ? 1 : running ? Math.max(.28, 1 / (samples + 1)) : 1 / (samples + 1);
  draw(blend, T.b, { a: T.cur, b: T.a }, { k });
  [T.a, T.b] = [T.b, T.a];
  samples++;
  let src = T.a;
  for (const i of [1, 2, 3]) {
    const x = T[`g${i}x`], y = T[`g${i}y`];
    draw(down, x, { a: src }, { dir: [1 / x.w, 1 / x.h], k: i === 1 ? 1 : 0 });
    draw(blur, y, { a: x }, { dir: [1 / x.w, 0] });
    draw(blur, x, { a: y }, { dir: [0, 1 / x.h] });
    src = x;
  }
  gl.useProgram(tone.p); gl.uniform1i(tone.u.plain, S.view ? 1 : 0);
  draw(tone, null, { a: T.a, b1: T.g1x, b2: T.g2x, b3: T.g3x }, { k: .035 * S.bloom });
  hud();
}

let hudAt = 0;
function rayAt(x, y) {
  const k = camera(eye), X = (2 * x - innerWidth) / innerHeight - eye.panX, Y = (innerHeight - 2 * y) / innerHeight - eye.panY, B = k.basis;
  const d = [0, 1, 2].map((i) => (X * B[i] + Y * B[i + 3]) * k.tan + B[i + 6]), l = Math.hypot(...d);
  return traceRay(k.pos, d.map((v) => v / l));
}
function hud() {
  const now = performance.now();
  if (now - hudAt < 120) return;
  hudAt = now;
  const state = samples >= 96 && !playing ? "halus" : fmt(fps) + " FPS";
  $("cam").textContent = `Kamera r = ${fmt(eye.dist, 1)} m, elevasi ${fmt(eye.elev, 1)}°. Resolusi ${fmt(scale * 100)}%, ${state}.`;
  if (!mouse) return ($("probe").textContent = "");
  const h = rayAt(mouse.x, mouse.y);
  const hit = h.hits.find((q) => q.r > D.r_inner && q.r < S.rout && (S.higher || q.order === 1));
  $("probe").textContent = hit ? `Kursor: disk r = ${fmt(hit.r, 1)} m, ${["", "citra langsung", "citra kedua"][hit.order] || "photon ring"}, g = ${fmt(hit.g, 2)}, v = ${fmt(Math.sqrt(1 / (hit.r - 2)), 2)} c`
    : h.status === 0 ? `Kursor: cahaya ditangkap horizon (b = ${fmt(h.b, 2)} m < 5,20 m)` : `Kursor: langit, cahaya dibelokkan ${fmt(h.deflection / rad, 1)}°`;
}

// -------------------------------------------------- solver check (float32 GPU)
function runTest() {
  const w = 480, h = 270, t = target(w, h, gl.RGBA32F), c = { ...eye, panX: 0, panY: 0 };
  const read = (v) => { traceTo(t, v, [0, 0], -1, c); const a = new Float32Array(w * h * 4); gl.readPixels(0, 0, w, h, gl.RGBA, gl.FLOAT, a); return a; };
  // Diagnostics record the first disk hit but must not stop the ray there.
  const r = validate(read(11), read(10), camera(c).pos, D.r_inner, S.rout);
  free(t); touch();
  return r;
}
$("run-test").onclick = () => {
  const r = runTest();
  $("test").textContent = `${r.ok ? "Cocok" : "TIDAK cocok"} pada ${fmt(r.rays)} sinar.\nSalah klasifikasi horizon: ${r.wrong}\nGalat sudut keluar: ${r.angle.toExponential(1)} rad\nGalat radius disk: ${r.radius.toExponential(1)}\nGalat g: ${r.g.toExponential(1)}` +
    (r.bc ? `\nb kritis terukur: ${fmt(r.bc, 3)} m (teori 5,196)` : "");
};
// GPU milliseconds per traced megapixel for the current view.
function bench(n = 12) {
  const t = target(800, 600), one = new Float32Array(4), read = () => gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.FLOAT, one);
  traceTo(t, 0, [0, 0], -1); read();
  const t0 = performance.now();
  for (let i = 0; i < n; i++) { traceTo(t, 0, [0, 0], -1); read(); }
  const ms = (performance.now() - t0) / n / .48;
  free(t); touch();
  return ms;
}
window.BH = { bench, S, eye, runTest, rayAt, get info() { return { fps, scale, auto, samples, time, playing, gpu: gl.getParameter((gl.getExtension("WEBGL_debug_renderer_info") || { UNMASKED_RENDERER_WEBGL: gl.RENDERER }).UNMASKED_RENDERER_WEBGL), err: gl.getError() }; } };
addEventListener("resize", touch);
syncUI();
requestAnimationFrame(frame);
