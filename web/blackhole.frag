#version 300 es
/* WebGL2 port of blender/geodesic_lensing.osl.  Same physics and stepping:
 * u'' + u = 3u^2 (u = 1/r, G=c=M=1), adaptive RK4, light collected at every
 * equatorial crossing.  Colours: Planck table from physics/accretion_disk.py. */
precision highp float;
precision highp int;
out vec4 frag;

uniform vec2 uRes, uJitter, uPan;
uniform vec3 uCam;            /* camera position in units of m */
uniform mat3 uBasis;          /* right, up, forward */
uniform float uTanHalf, uTime, uSample;
uniform float uRin, uRout, uTau, uHeight, uTurb, uKnots, uLife, uPre, uSeed;
uniform float uKelvin, uTexp, uIexp, uGain, uDoppler, uRedshift, uStars, uNebula;
uniform float uMaxDPhi, uMaxDU;
uniform sampler2D uSky;
uniform int uMaxCross, uView; /* 0 image, 1 g map, 2 image order, 10 + 11 diagnostics, 20 bakes the nebula */

const float PI = 3.14159265358979, TAU = 6.28318530717959;
const int N = 24;
const vec3 LUT[N] = vec3[N](
  vec3(1.000000, 0.029241, 0.000000),
  vec3(1.000000, 0.057187, 0.000000),
  vec3(1.000000, 0.090815, 0.000000),
  vec3(1.000000, 0.130125, 0.000000),
  vec3(1.000000, 0.175097, 0.000000),
  vec3(1.000000, 0.225635, 0.000000),
  vec3(1.000000, 0.281534, 0.013341),
  vec3(1.000000, 0.342450, 0.043349),
  vec3(1.000000, 0.407868, 0.086916),
  vec3(1.000000, 0.477094, 0.146655),
  vec3(1.000000, 0.549241, 0.224735),
  vec3(1.000000, 0.623237, 0.322579),
  vec3(1.000000, 0.697854, 0.440584),
  vec3(1.000000, 0.771760, 0.577904),
  vec3(1.000000, 0.843610, 0.732376),
  vec3(1.000000, 0.912151, 0.900621),
  vec3(0.927348, 0.905401, 1.000000),
  vec3(0.793155, 0.821233, 1.000000),
  vec3(0.692886, 0.754492, 1.000000),
  vec3(0.616726, 0.701058, 1.000000),
  vec3(0.558023, 0.657925, 1.000000),
  vec3(0.512173, 0.622852, 1.000000),
  vec3(0.475930, 0.594146, 1.000000),
  vec3(0.446962, 0.570504, 1.000000));

vec3 planck(float T) {
  float x = clamp(log(max(T, 1.) / 1000.) / log(16.), 0., 1.) * float(N - 1);
  int i = min(int(x), N - 2);
  return mix(LUT[i], LUT[i + 1], x - float(i)) * smoothstep(300., 1000., T);
}

/* PCG-style integer hash: deterministic on every GPU. */
uvec3 hash3(uvec3 v) {
  v = v * 1664525u + 1013904223u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  v ^= v >> 16u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  return v;
}
vec3 cell(vec3 p) { return vec3(hash3(uvec3(ivec3(floor(p)) + 40000)) >> 8u) / 16777216.; }

/* Gradient noise with a light one-word hash; it dominates the frame cost. */
float grad(uint h, vec3 f) {
  h ^= h >> 15u; h *= 0x2c1b3c6du; h ^= h >> 12u; h *= 0x297a2d39u; h >>= 28u;
  float u = h < 8u ? f.x : f.y, v = h < 4u ? f.y : (h == 12u || h == 14u ? f.x : f.z);
  return ((h & 1u) == 0u ? u : -u) + ((h & 2u) == 0u ? v : -v);
}
float snoise(vec3 p) {
  vec3 fl = floor(p), f = p - fl, s = f * f * f * (f * (f * 6. - 15.) + 10.);
  const uvec3 K = uvec3(0x8da6b343u, 0xd8163841u, 0xcb1ab31fu);
  uvec3 a = uvec3(ivec3(fl)) * K, b = a + K;
  uint aa = a.x + a.y, ba = b.x + a.y, ab = a.x + b.y, bb = b.x + b.y;
  return .982 * mix(
    mix(mix(grad(aa + a.z, f), grad(ba + a.z, f - vec3(1, 0, 0)), s.x),
        mix(grad(ab + a.z, f - vec3(0, 1, 0)), grad(bb + a.z, f - vec3(1, 1, 0)), s.x), s.y),
    mix(mix(grad(aa + b.z, f - vec3(0, 0, 1)), grad(ba + b.z, f - vec3(1, 0, 1)), s.x),
        mix(grad(ab + b.z, f - vec3(0, 1, 1)), grad(bb + b.z, f - vec3(1)), s.x), s.y), s.z);
}
float fbm(vec3 q, int oct) {
  float a = .5, s = 0.;
  for (int i = 0; i < oct; i++) {
    s += a * snoise(q);
    q = q * 2.07 + vec3(17.3, 5.1, 9.7);
    a *= .52;
  }
  return s;
}

/* Every fluid element follows theta = theta0 + Omega(r) t. */
vec2 eddies(float r, float phi, float age, float seed) {
  float q = phi - age / (r * sqrt(r)), c = cos(q), s = sin(q), lr = 9. * log(r);
  vec3 sd = seed * vec3(31.7, 17.9, 7.3);
  float broad = fbm(vec3(1.5 * c, 1.5 * s, .45 * lr) + sd, 2);
  float mid = fbm(vec3(3.6 * c, 3.6 * s, 1.5 * lr) + sd * 1.7, 3);
  float fine = fbm(vec3(5. * c, 5. * s, 6.5 * lr) + sd * 2.3, 2);
  return vec2(1.25 * broad + 1.15 * mid + fine, broad + .6 * mid);
}
vec2 turbulence(float r, float phi) {
  float x0 = uTime / uLife + .25, x1 = x0 + .5;
  vec2 f = fract(vec2(x0, x1)), w = sin(PI * f);
  w *= w;
  /* Seeds repeat after 64 generations so they stay in hash range. */
  vec2 g = mod(floor(vec2(x0, x1)), 64.);
  return (w.x * eddies(r, phi, uPre + f.x * uLife, uSeed + g.x * 2.)
        + w.y * eddies(r, phi, uPre + f.y * uLife, uSeed + g.y * 2. + 1.)) / length(w);
}
float knots(float r, float phi) {
  float ring = floor(log(r) / .045), sum = 0.;
  for (int k = -1; k <= 1; k++) {
    float i = ring + float(k), rc = exp((i + .5) * .045), n = 18.;
    float q = fract((phi - uTime / (rc * sqrt(rc))) / TAU + cell(vec3(i, uSeed, 5)).x) * n;
    float j = floor(q), pick = cell(vec3(i, j, uSeed + 3.)).x;
    if (pick > .72) {
      float x = (q - j - .5) / .16, y = (r - rc) / (.45 * .045 * r);
      sum += exp(-x * x - y * y) * (pick - .72) / .28;
    }
  }
  return sum;
}

vec3 starLayer(vec3 d, float cells, float keep, float size) {
  vec3 a = abs(d);
  float face, u, v;
  if (a.x >= a.y && a.x >= a.z) { face = d.x > 0. ? 0. : 1.; u = d.y / a.x; v = d.z / a.x; }
  else if (a.y >= a.z) { face = d.y > 0. ? 2. : 3.; u = d.x / a.y; v = d.z / a.y; }
  else { face = d.z > 0. ? 4. : 5.; u = d.x / a.z; v = d.y / a.z; }
  vec2 g = atan(vec2(u, v)) / (PI / 4.) * cells, id = floor(g);
  vec3 key = vec3(id, face * 13. + cells), rnd = cell(key);
  if (rnd.x > keep) return vec3(0);
  vec2 p = (g - id - .2 - .6 * cell(key + vec3(701, 337, 11)).xy) * (PI / 4.) / cells;
  /* Never smaller than about a pixel, keeping total flux: no twinkling. */
  float s0 = size * (.8 + .7 * rnd.y * rnd.y), s = max(s0, .8 * 2. * uTanHalf / uRes.y);
  return planck(mix(2800., 13000., rnd.z * rnd.z)) * (.05 + 1.6 * pow(rnd.y, 9.))
       * (s0 * s0) / (s * s) * exp(-dot(p, p) / (s * s));
}
/* The nebula never changes, so it is evaluated once into an equirect map. */
vec3 nebula(vec3 d) {
  float b = dot(d, normalize(vec3(.32, -.28, .90))) / .30;
  float cloud = .5 + fbm(d * 2.6, 5), dust = smoothstep(.35, .75, .5 + fbm(d * 5.5 + vec3(4, 9, 2), 5));
  return exp(-b * b) * max(cloud, 0.) * (1. - .75 * dust)
       * mix(vec3(.010, .017, .034), vec3(.036, .019, .016), clamp(cloud, 0., 1.));
}
vec3 sky(vec3 d) {
  return (starLayer(d, 45., .20, .0005) * 2.6 + starLayer(d, 110., .20, .0004)
        + starLayer(d, 220., .20, .00034) * .4) * uStars
        + uNebula * textureLod(uSky, vec2(atan(d.y, d.x) / TAU + .5, acos(clamp(d.z, -1., 1.)) / PI), 0.).rgb;
}

vec2 rhs(vec2 y) { return vec2(y.y, y.x * (3. * y.x - 1.)); }
vec2 rk4(vec2 y, float h) {
  vec2 a = rhs(y), b = rhs(y + .5 * h * a), c = rhs(y + .5 * h * b), d = rhs(y + h * c);
  return y + h / 6. * (a + 2. * b + 2. * c + d);
}

/* Light and opacity where the ray meets the disk; g is returned for the map. */
vec4 disk(float r, vec3 pos, vec3 rd, float lz, float lperp, float lapse0, float jit, out float gfull) {
  float grav = sqrt(1. - 2. / r) / lapse0;
  gfull = sqrt(1. - 3. / r) / (1. - lz / (r * sqrt(r))) / lapse0;
  if (uView != 0) return vec4(0);
  float g = pow(grav, uRedshift) * pow(gfull / grav, uDoppler);
  float mu = clamp(gfull * lapse0 * lperp / r, .02, 1.);
  float x = sqrt(uRin / r), T = x * sqrt(x) * sqrt(sqrt(max(1. - x, 0.))) / .4880092;
  float env = (1. - smoothstep(.30 * uRout, uRout, r)) * smoothstep(uRin, uRin * 1.06, r);
  if (env <= 0.) return vec4(0);
  /* One depth sample per frame, jittered; accumulation integrates the slab. */
  vec3 q = pos * r + rd * (uHeight * r * .12 / max(abs(rd.z), .12) * jit);
  float rq = max(length(q.xy), uRin * 1.001), aq = atan(q.y, q.x);
  vec2 t = turbulence(rq, aq);
  float kn = uKnots > 0. ? uKnots * knots(rq, aq) : 0.;
  float tau = uTau * env * exp(clamp(uTurb * 2.6 * t.x, -4., 2.)) * (1. + kn);
  float al = 1. - exp(-tau / mu);
  float Tobs = g * T * max(1. + .22 * uTurb * t.y + .10 * kn, .3);
  float fil = mix(1., clamp(exp(1.7 * t.x), .12, 3.), min(uTurb, 1.));
  return vec4(uGain * fil * pow(Tobs, 4. * uIexp) * planck(uKelvin * pow(Tobs, uTexp)), al);
}

vec3 gColour(float g) {   /* blue: shifted up, white: g = 1, red: shifted down */
  float s = clamp((g - 1.) / .5, -1., 1.);
  return s > 0. ? mix(vec3(.86), vec3(.05, .20, .85), s) : mix(vec3(.86), vec3(.75, .04, .03), -s);
}

void main() {
  if (uView == 20) {
    vec2 a = gl_FragCoord.xy / uRes * vec2(TAU, PI);
    frag = vec4(nebula(vec3(-sin(a.y) * cos(a.x), -sin(a.y) * sin(a.x), cos(a.y))), 1.);
    return;
  }
  vec2 ndc = (2. * (gl_FragCoord.xy + uJitter) - uRes) / uRes.y - uPan;
  vec3 d = normalize(uBasis * vec3(ndc * uTanHalf, 1.));
  float r0 = length(uCam);
  vec3 er = uCam / r0;
  float cpsi = dot(d, er);
  vec3 tang = d - cpsi * er;
  float spsi = max(length(tang), 1e-6);
  vec3 e2 = tang / spsi;
  float u0 = 1. / r0, lapse0 = sqrt(1. - 2. * u0), b = r0 * spsi / lapse0;
  vec2 y = vec2(u0, -cpsi / spsi * u0 * lapse0);
  float lz = -b * (er.x * e2.y - er.y * e2.x), lperp = sqrt(max(b * b - lz * lz, 0.));
  float phic = atan(-er.z, e2.z);
  if (phic <= 1e-6) phic += PI;
  if (phic <= 1e-6) phic += PI;

  float phi = 0., trans = 1., g1 = 0., r1 = 0.;
  int status = 2, nc = 0;
  vec3 acc = vec3(0);
  for (int i = 0; i < 260; i++) {
    float h = min(uMaxDPhi, uMaxDU / (abs(y.y) + 1e-6));
    bool land = phi + h >= phic;
    if (land) h = phic - phi;
    vec2 n = rk4(y, h);
    if (n.x <= 0.) {                          /* escaped */
      float s = clamp(-y.x / min(y.y, -1e-9), 0., h);
      for (int k = 0; k < 2; k++) {
        vec2 t = rk4(y, s);
        s = clamp(s - t.x / min(t.y, -1e-9), 0., h);
      }
      phi += s; status = 1; break;
    }
    if (n.x >= .5) { status = 0; break; }     /* r <= 2m: captured */
    y = n; phi += h;
    if (land) {
      phic += PI;
      nc++;
      float r = 1. / y.x;
      if (nc == 1) r1 = r;
      if (r > uRin && r < uRout && nc <= uMaxCross) {
        vec3 pos = cos(phi) * er + sin(phi) * e2;
        vec3 rd = normalize(-y.y * pos + y.x * (-sin(phi) * er + cos(phi) * e2));
        float jit = uSample < 0. ? 0. : 3. * (cell(vec3(gl_FragCoord.xy, uSample * 8. + float(nc))).x - .5);
        float g;
        vec4 e = disk(r, pos, rd, lz, lperp, lapse0, jit, g);
        if (nc == 1) g1 = g;
        if (uView == 0) { acc += trans * e.a * e.rgb; trans *= 1. - e.a; }
        else if (uView == 1) { acc = gColour(g); trans = 0.; }
        else if (uView == 2) {
          acc = nc == 1 ? vec3(.90, .52, .12) : nc == 2 ? vec3(.10, .50, .85) : vec3(.85, .85, .80);
          acc *= .55 + .45 * step(.5, fract(log(r) * 4.));
          trans = 0.;
        }
        if (trans < .004) { status = 3; break; }
      }
    }
  }
  if (uView == 10) { frag = vec4(phi, float(status), r1, g1); return; }
  if (uView == 11) { frag = vec4(d, 1.); return; }
  if (status == 1) acc += trans * sky(cos(phi) * er + sin(phi) * e2) * (uView == 0 ? 1. : .35);
  frag = vec4(min(acc, vec3(200.)), 1.);
}
