// Double-precision reference tracer (much finer RK4 steps than the shader).
// Used for the cursor read-out and for checking the GPU.
const BC = 3 * Math.sqrt(3);
function rk4(u, w, h) {
  const f = (x) => x * (3 * x - 1);
  const w2 = w + h / 2 * f(u), u2 = u + h / 2 * w, w3 = w + h / 2 * f(u2), u3 = u + h / 2 * w2;
  const w4 = w + h * f(u3), u4 = u + h * w3;
  return [u + h / 6 * (w + 2 * w2 + 2 * w3 + w4), w + h / 6 * (f(u) + 2 * f(u2) + 2 * f(u3) + f(u4))];
}
export function traceRay(cam, d, maxPhi = 0.04, maxU = 0.006) {
  const r0 = Math.hypot(...cam), er = cam.map((v) => v / r0), c = d[0] * er[0] + d[1] * er[1] + d[2] * er[2];
  const t = d.map((v, i) => v - c * er[i]), s = Math.max(Math.hypot(...t), 1e-12), e2 = t.map((v) => v / s);
  const lapse = Math.sqrt(1 - 2 / r0), b = r0 * s / lapse, lz = -b * (er[0] * e2[1] - er[1] * e2[0]);
  let u = 1 / r0, w = -c / s * u * lapse, phi = 0, next = Math.atan2(-er[2], e2[2]);
  while (next <= 1e-6) next += Math.PI;
  const hits = [];
  let status = 2;
  for (let i = 0; i < 20000; i++) {
    let h = Math.min(maxPhi, maxU / (Math.abs(w) + 1e-9));
    const land = phi + h >= next;
    if (land) h = next - phi;
    const [a, q] = rk4(u, w, h);
    if (a <= 0) {
      let x = Math.min(Math.max(-u / Math.min(w, -1e-15), 0), h);
      for (let k = 0; k < 5; k++) { const [m, n] = rk4(u, w, x); x = Math.min(Math.max(x - m / Math.min(n, -1e-15), 0), h); }
      phi += x; status = 1; break;
    }
    if (a >= .5) { status = 0; break; }
    u = a; w = q; phi += h;
    if (land) {
      next += Math.PI;
      const r = 1 / u;
      hits.push({ r, order: hits.length + 1, g: r > 3 ? Math.sqrt(1 - 3 / r) / (1 - lz / r ** 1.5) / lapse : 0 });
    }
  }
  // Total bending: exit angle minus that of a straight line in flat space.
  return { status, phi, b, hits, deflection: status === 1 ? phi - Math.acos(Math.min(1, Math.max(-1, c))) : NaN };
}
export function validate(dir, res, cam, rin, rout) {
  let wrong = 0, rays = 0, maxCap = 0, minEsc = Infinity;
  const A = [], R = [], G = [];
  for (let p = 0; p < dir.length / 4; p += 3) {
    const d = [dir[p * 4], dir[p * 4 + 1], dir[p * 4 + 2]], l = Math.hypot(...d);
    const x = traceRay(cam, d.map((v) => v / l)), st = res[p * 4 + 1];
    rays++;
    if (st === 0) maxCap = Math.max(maxCap, x.b);
    if (st === 1 && x.b > 4.5) minEsc = Math.min(minEsc, x.b);
    if (Math.abs(x.b - BC) > 1e-3 && st !== x.status) wrong++;
    if (st === 1 && x.status === 1 && Math.abs(x.b - BC) > .02) A.push(Math.abs(res[p * 4] - x.phi));
    const h = x.hits[0];
    if (h && h.r > rin + .01 && h.r < rout - .1) { R.push(Math.abs(res[p * 4 + 2] / h.r - 1)); G.push(Math.abs(res[p * 4 + 3] / h.g - 1)); }
  }
  const q = (a) => a.length ? a.sort((m, n) => m - n)[Math.floor(.999 * (a.length - 1))] : 0;
  const o = { rays, wrong, angle: q(A), radius: q(R), g: q(G), bc: maxCap && minEsc < 6 ? (maxCap + minEsc) / 2 : 0 };
  o.ok = !wrong && o.angle < 1e-3 && o.radius < 1e-3 && o.g < 1e-3;
  return o;
}
