"""Numerical null-geodesic integration (NumPy, batched).

1. Schwarzschild, Binet form   u'' + u = 3 m u^2,  u = 1/r
     * fixed-step RK4          -> convergence tests
     * adaptive RK4            -> reference solver (step doubling)
     * shader_scheme           -> same stepping as blender/geodesic_lensing.osl
2. Kerr, Hamiltonian form in Cartesian Kerr-Schild coordinates.
3. Quadrature for the deflection angle, an RK4-independent reference.
"""
from __future__ import annotations

import numpy as np

CAPTURED, ESCAPED, UNFINISHED = 0, 1, 2


# ---------------------------------------------------------------- Schwarzschild
def binet_rhs(u, w, m=1.0):
    return w, 3.0 * m * u * u - u


def rk4_step(u, w, h, m=1.0):
    k1u, k1w = binet_rhs(u, w, m)
    k2u, k2w = binet_rhs(u + 0.5 * h * k1u, w + 0.5 * h * k1w, m)
    k3u, k3w = binet_rhs(u + 0.5 * h * k2u, w + 0.5 * h * k2w, m)
    k4u, k4w = binet_rhs(u + h * k3u, w + h * k3w, m)
    return (u + h / 6.0 * (k1u + 2 * k2u + 2 * k3u + k4u),
            w + h / 6.0 * (k1w + 2 * k2w + 2 * k3w + k4w))


def invariant(u, w, m=1.0):
    """(E/L)^2 = 1/b^2 = u'^2 + u^2 - 2 m u^3, constant on a geodesic."""
    return w * w + u * u - 2.0 * m * u ** 3


def initial_conditions(r0, b, inward=True, m=1.0):
    u0 = np.full_like(np.asarray(b, float), 1.0 / r0)
    w2 = 1.0 / np.asarray(b, float) ** 2 - u0 ** 2 + 2 * m * u0 ** 3
    w0 = np.sqrt(np.maximum(w2, 0.0))
    return u0, w0 if inward else -w0


def _root_u0(u, w, h, m=1.0):
    """phi offset at which u reaches 0 within a step of size h (Newton + RK4)."""
    d = np.clip(-u / np.where(w < -1e-300, w, -1e-300), 0.0, h)
    for _ in range(6):
        uu, ww = rk4_step(u, w, d, m)
        d = np.clip(d - uu / np.where(ww < -1e-300, ww, -1e-300), 0.0, h)
    return d


def trace_fixed(u, w, h, phi_max=60.0, m=1.0):
    """Fixed-step RK4 until capture (u >= 1/2m) or escape (u <= 0)."""
    u, w = np.array(u, float), np.array(w, float)
    phi = np.zeros_like(u)
    status = np.full(u.shape, UNFINISHED)
    drift, inv0 = np.zeros_like(u), invariant(u, w, m)
    live = np.ones(u.shape, bool)
    while live.any() and phi[live].min() < phi_max:
        i = np.flatnonzero(live)
        un, wn = rk4_step(u[i], w[i], h, m)
        esc, cap = un <= 0, un >= 1 / (2 * m)
        d = np.full(i.shape, h)
        if esc.any():
            d[esc] = _root_u0(u[i][esc], w[i][esc], h, m)
            un[esc], wn[esc] = rk4_step(u[i][esc], w[i][esc], d[esc], m)
        phi[i] += d
        u[i], w[i] = un, wn
        # Drift is compared only outside the horizon.
        ok = ~cap
        drift[i[ok]] = np.maximum(
            drift[i[ok]], np.abs(invariant(un[ok], wn[ok], m) / inv0[i[ok]] - 1))
        status[i[esc]], status[i[cap]] = ESCAPED, CAPTURED
        live[i[esc | cap]] = False
    return dict(phi=phi, u=u, w=w, status=status, drift=drift)


def trace_adaptive(u, w, tol=1e-11, h0=0.02, hmax=0.25, phi_max=80.0, m=1.0):
    """Adaptive RK4: step doubling with per-ray error control."""
    u, w = np.array(u, float), np.array(w, float)
    phi, h = np.zeros_like(u), np.full_like(u, h0)
    status = np.full(u.shape, UNFINISHED)
    drift, inv0 = np.zeros_like(u), invariant(u, w, m)
    steps = np.zeros(u.shape, int)
    live = np.ones(u.shape, bool)
    for _ in range(200000):
        i = np.flatnonzero(live)
        if not i.size:
            break
        ui, wi, hi = u[i], w[i], h[i]
        u1, w1 = rk4_step(ui, wi, hi, m)
        uh, wh = rk4_step(ui, wi, hi / 2, m)
        u2, w2 = rk4_step(uh, wh, hi / 2, m)
        scale = 1.0 + np.abs(wi)
        err = np.maximum(np.abs(u2 - u1), np.abs(w2 - w1)) / (15 * tol * scale)
        ok = err <= 1.0
        h[i] = np.minimum(hmax, hi * np.clip(
            0.9 * np.maximum(err, 1e-12) ** -0.2, 0.2, 4.0))
        j = i[ok]
        if not j.size:
            continue
        un, wn, uo, wo, hj = u2[ok], w2[ok], ui[ok], wi[ok], hi[ok]
        esc, cap = un <= 0, un >= 1 / (2 * m)
        d = hj.copy()
        if esc.any():
            d[esc] = _root_u0(uo[esc], wo[esc], hj[esc], m)
            un[esc], wn[esc] = rk4_step(uo[esc], wo[esc], d[esc], m)
        phi[j] += d
        u[j], w[j] = un, wn
        steps[j] += 1
        keep = ~cap
        drift[j[keep]] = np.maximum(drift[j[keep]], np.abs(
            invariant(un[keep], wn[keep], m) / inv0[j[keep]] - 1))
        status[j[esc]], status[j[cap]] = ESCAPED, CAPTURED
        live[j[esc | cap | (phi[j] > phi_max)]] = False
    return dict(phi=phi, u=u, w=w, status=status, drift=drift, steps=steps)


def shader_scheme(u, w, phi_cross, max_dphi=0.10, max_du=0.02, max_steps=400,
                  n_cross=4, dtype=np.float32):
    """The OSL shader's stepping, in the shader's precision (float32).

    Equatorial-plane crossings happen at known angles phi_n = phi_cross + n*pi,
    so each step is clipped to land exactly on the next one: the hit radius
    needs no interpolation.
    """
    f = dtype
    u, w = np.array(u, f), np.array(w, f)
    phi, nxt = np.zeros_like(u), np.array(phi_cross, f)
    nhit = np.zeros(u.shape, int)
    hits = np.full((n_cross,) + u.shape, np.nan, f)
    status = np.full(u.shape, UNFINISHED)
    steps = np.zeros(u.shape, int)
    live = np.ones(u.shape, bool)
    for _ in range(max_steps):
        i = np.flatnonzero(live)
        if not i.size:
            break
        h = np.minimum(f(max_dphi), f(max_du) / (np.abs(w[i]) + f(1e-6)))
        land = phi[i] + h >= nxt[i]
        h = np.where(land, nxt[i] - phi[i], h).astype(f)
        un, wn = rk4_step(u[i], w[i], h, f(1))
        un, wn = un.astype(f), wn.astype(f)
        esc, cap = un <= 0, un >= f(0.5)
        if esc.any():
            d = np.clip(-u[i][esc] / np.minimum(w[i][esc], f(-1e-9)), 0, h[esc])
            for _k in range(2):
                a, b = rk4_step(u[i][esc], w[i][esc], d, f(1))
                d = np.clip(d - a / np.minimum(b, f(-1e-9)), 0, h[esc])
            h[esc] = d
        phi[i] += h
        u[i], w[i] = un, wn
        steps[i] += 1
        done = esc | cap
        hit = land & ~done
        k = i[hit]
        good = nhit[k] < n_cross
        hits[nhit[k][good], k[good]] = 1 / un[hit][good]
        nhit[k] += 1
        nxt[k] += f(np.pi)
        status[i[esc]], status[i[cap]] = ESCAPED, CAPTURED
        live[i[done]] = False
    return dict(phi=phi, status=status, hits=hits, steps=steps)


def deflection_quadrature(b, n=400, m=1.0):
    """Total deflection (infinity to infinity) by Gauss-Legendre quadrature of
    the orbit integral.  The turning-point singularity is removed analytically,
    so this shares no code or method with the RK4 solvers."""
    x, wt = np.polynomial.legendre.leggauss(n)
    s, wt = 0.5 * (x + 1), 0.5 * wt
    out = []
    for bi in np.atleast_1d(b):
        r = np.sort(np.roots([2 * m, -1.0, 0.0, 1.0 / bi ** 2]).real)
        u1, u2, u3 = r
        u = u2 * (1 - s * s)
        out.append(2 * np.sum(wt * 2 * np.sqrt(u2)
                              / np.sqrt(2 * m * (u3 - u) * (u - u1))) - np.pi)
    return np.array(out)


def critical_impact_bisect(solver, lo=4.0, hi=7.0, r0=1000.0, n=44):
    """Capture/escape boundary found from trajectories only."""
    for _ in range(n):
        mid = 0.5 * (lo + hi)
        s = solver(*initial_conditions(r0, np.array([mid])))["status"][0]
        lo, hi = (mid, hi) if s == CAPTURED else (lo, mid)
    return 0.5 * (lo + hi)


# ------------------------------------------------------------------------- Kerr
def _ks(x, a):
    """Kerr-Schild r, f, k and the pieces their gradients need (x: 3xN)."""
    X, Y, Z = x
    w = X * X + Y * Y + Z * Z - a * a
    D = np.sqrt(w * w + 4 * a * a * Z * Z)
    r2 = 0.5 * (w + D)
    r = np.sqrt(r2)
    S = r2 * r2 + a * a * Z * Z
    f = 2 * r2 * r / S
    Q = r2 + a * a
    # Ingoing form: regular at the horizon for future-directed infalling rays.
    k = np.array([(r * X + a * Y) / Q, (r * Y - a * X) / Q, Z / r])
    return r, f, k, w, D, S, Q


def kerr_rhs(x, p, a):
    """Hamilton's equations for H = (|p|^2 - pt^2 - f (k.p - pt)^2)/2, pt=-1.

    g^{mu nu} = eta - f l^mu l^nu with l^mu = (-1, k).

    These are future-directed photons.  A photon traced BACKWARDS from a camera
    around a hole of spin a follows the future-directed path around spin -a
    (time reversal), so imaging code passes -a and flips the sign of Lz.
    """
    X, Y, Z = x
    r, f, k, w, D, S, Q = _ks(x, a)
    A = (k * p).sum(0) + 1.0
    gr = np.array([X * (1 + w / D), Y * (1 + w / D),
                   Z * (1 + (w + 2 * a * a) / D)]) / (2 * r)
    z0 = np.zeros_like(X)
    gS = 4 * r ** 3 * gr + np.array([z0, z0, 2 * a * a * Z])
    gf = 2 * r * r * (3 * S * gr - r * gS) / S ** 2
    one = np.ones_like(X)
    gkx = (X * gr + np.array([r, a * one, z0]) - 2 * r * k[0] * gr) / Q
    gky = (Y * gr + np.array([-a * one, r, z0]) - 2 * r * k[1] * gr) / Q
    gkz = (np.array([z0, z0, one]) - k[2] * gr) / r
    dx = p - f * A * k
    dp = 0.5 * A * A * gf + f * A * (gkx * p[0] + gky * p[1] + gkz * p[2])
    return dx, dp


def kerr_hamiltonian(x, p, a):
    _, f, k, *_ = _ks(x, a)
    return 0.5 * ((p * p).sum(0) - 1.0 - f * ((k * p).sum(0) + 1.0) ** 2)


def kerr_constants(x, p, a):
    """Lz and Carter's Q (photon, E = 1), evaluated in Kerr-Schild form."""
    r = _ks(x, a)[0]
    Lz = x[0] * p[1] - x[1] * p[0]
    ct = np.clip(x[2] / r, -1, 1)
    st = np.sqrt(np.maximum(1 - ct * ct, 1e-30))
    rho = np.maximum(np.hypot(x[0], x[1]), 1e-30)
    # p_theta = p . dx/dtheta at fixed r (same in BL and Kerr-Schild).
    pth = (p[0] * x[0] + p[1] * x[1]) / rho * np.sqrt(r * r + a * a) * ct - p[2] * r * st
    return Lz, pth ** 2 + ct ** 2 * (Lz ** 2 / st ** 2 - a * a)


def kerr_null_momentum(x, d, a):
    """Covariant p with E=1 whose spatial part is s*d, s from H = 0."""
    d = d / np.linalg.norm(d, axis=0)
    _, f, k, *_ = _ks(x, a)
    kd = (k * d).sum(0)
    A, B, C = 1 - f * kd ** 2, -f * kd, -(1 + f)
    return d * (-B + np.sqrt(B * B - A * C)) / A


def kerr_trace(x, p, a, quality=0.04, r_escape=None, max_steps=20000,
               track=False):
    """RK4 in the affine parameter; step proportional to distance to horizon."""
    x, p = np.array(x, float), np.array(p, float)
    rh = 1 + np.sqrt(1 - a * a)
    n = x.shape[1]
    r_escape = r_escape or 1.05 * _ks(x, a)[0].max()
    status = np.full(n, UNFINISHED)
    live = np.ones(n, bool)
    drift = np.zeros((3, n))
    if track:
        L0, Q0 = kerr_constants(x, p, a)
    for _ in range(max_steps):
        i = np.flatnonzero(live)
        if not i.size:
            break
        xi, pi = x[:, i], p[:, i]
        h = quality * np.maximum(_ks(xi, a)[0] - 0.8 * rh, 0.05)
        k1 = kerr_rhs(xi, pi, a)
        k2 = kerr_rhs(xi + h / 2 * k1[0], pi + h / 2 * k1[1], a)
        k3 = kerr_rhs(xi + h / 2 * k2[0], pi + h / 2 * k2[1], a)
        k4 = kerr_rhs(xi + h * k3[0], pi + h * k3[1], a)
        xn = xi + h / 6 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
        pn = pi + h / 6 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
        x[:, i], p[:, i] = xn, pn
        r = _ks(xn, a)[0]
        cap = r <= rh * 1.0005
        esc = (r > r_escape) & ((xn * k1[0]).sum(0) > 0)
        if track:
            g = ~cap
            L, Q = kerr_constants(xn[:, g], pn[:, g], a)
            j = i[g]
            drift[0, j] = np.maximum(drift[0, j], np.abs(kerr_hamiltonian(xn[:, g], pn[:, g], a)))
            drift[1, j] = np.maximum(drift[1, j], np.abs(L - L0[j]))
            drift[2, j] = np.maximum(drift[2, j], np.abs(Q - Q0[j]))
        status[i[cap]], status[i[esc]] = CAPTURED, ESCAPED
        live[i[cap | esc]] = False
    return dict(x=x, p=p, status=status, drift=drift)


def kerr_critical_bisect(a, prograde=True, r0=500.0, width=64):
    """Equatorial capture boundary |Lz/E| from integrated rays (batched)."""
    s = 1.0 if prograde else -1.0
    lo, hi = 1.0, 9.0
    while hi - lo > 1e-6:
        b = np.linspace(lo, hi, width)
        x = np.array([np.full(width, r0), np.zeros(width), np.zeros(width)])
        dy = s * b / r0
        d = np.array([-np.sqrt(1 - dy ** 2), dy, np.zeros(width)])
        p = kerr_null_momentum(x, d, a)
        for _ in range(4):                     # iterate to the requested Lz
            Lz = x[0] * p[1]
            dy *= (s * b) / Lz
            p = kerr_null_momentum(x, np.array([-np.sqrt(1 - dy ** 2), dy, 0 * dy]), a)
        st = kerr_trace(x, p, a, quality=0.06)["status"]
        k = np.flatnonzero(st == CAPTURED).max()
        lo, hi = b[k], b[min(k + 1, width - 1)]
    return 0.5 * (lo + hi)
