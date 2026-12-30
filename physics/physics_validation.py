"""Run every physics test and write documentation/VALIDATION_REPORT.md.

    python physics/physics_validation.py            (needs only NumPy)

Nothing in the report is typed by hand: all numbers come from this run, plus
documentation/shader_validation.json when rendering/validate_shader.py has
measured the actual Cycles shader.  Exit code 1 if any test fails.
"""
from __future__ import annotations

import json
import platform
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accretion_disk as ad            # noqa: E402
import blackhole_physics as bp         # noqa: E402
import geodesic_solver as gs           # noqa: E402
import relativistic_effects as rel     # noqa: E402

BH = bp.SchwarzschildBlackHole()
BC = BH.critical_impact
DOC = bp.PROJECT_ROOT / "documentation"


def row(name, value, expected, error, tol, fmt=".6g"):
    return dict(name=name, value=format(value, fmt), expected=format(expected, fmt),
                error=f"{error:.2e}", tol=f"{tol:.0e}", ok=bool(error <= tol))


def t_radii():
    """Radii recovered from the dynamics, not from the formulas being tested."""
    out = []
    # Horizon: root of g_tt.
    lo, hi = 1.0, 3.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if 1 - 2 / mid < 0 else (lo, mid)
    out.append(row("rs: root of g_tt", mid, 2.0, abs(mid - 2), 1e-12))
    # Photon sphere: maximum of the photon potential (1-2/r)/r^2.
    r = np.linspace(2.5, 3.5, 200001)
    v = (1 - 2 / r) / r ** 2
    k = v.argmax()
    out.append(row("rph: maximum of V = (1-2/r)/r^2", r[k], 3.0, abs(r[k] - 3), 1e-4))
    # A photon launched tangentially at r=3 must stay there.
    s = gs.trace_fixed(np.array([1 / 3]), np.array([0.0]), 0.01, phi_max=2 * np.pi)
    e = abs(1 / s["u"][0] - 3)
    out.append(row("rph: r after one full RK4 orbit at r=3", 1 / s["u"][0], 3.0, e, 1e-9))
    # ISCO: minimum of circular-orbit energy.
    r = np.linspace(5, 7, 200001)
    k = BH.orbital_energy(r).argmin()
    out.append(row("rISCO: minimum of circular-orbit energy", r[k], 6.0, abs(r[k] - 6), 1e-3))
    return "Radii (tests 1-3)", out


def t_critical():
    a = gs.critical_impact_bisect(lambda u, w: gs.trace_adaptive(u, w, tol=1e-12))
    out = [row("b_c from capture/escape bisection (adaptive RK4)", a, BC, abs(a - BC), 1e-8, ".10f")]
    b = BC * np.array([1 - 1e-6, 1 + 1e-6])
    s = gs.trace_adaptive(*gs.initial_conditions(1000.0, b))["status"]
    good = s[0] == gs.CAPTURED and s[1] == gs.ESCAPED
    out.append(row("b_c(1-1e-6) captured and b_c(1+1e-6) escapes", float(good), 1, float(not good), 0))
    c = gs.critical_impact_bisect(
        lambda u, w: gs.shader_scheme(u, w, np.full_like(u, 1e9), n_cross=1), r0=100.0, n=26)
    out.append(row("b_c from the shader stepping scheme (float32)", c, BC, abs(c - BC), 1e-3, ".7f"))
    return "Critical impact parameter (tests 4-5)", out


def t_deflection():
    b = np.array([5.2, 5.3, 5.5, 6, 8, 12, 30, 100.0])
    ref = gs.deflection_quadrature(b)
    u0, w0 = np.zeros_like(b), 1 / b                 # start exactly at infinity
    # A tiny u keeps the escape test (u <= 0) from firing on the first step.
    s = gs.trace_adaptive(u0 + 1e-15, w0, tol=1e-12)
    a = s["phi"] - np.pi
    out = [row(f"deflection b={bi:g} m [rad]", ai, ri, abs(ai - ri), 1e-7, ".9f")
           for bi, ai, ri in zip(b, a, ref)]
    bw = np.array([1e3, 1e4, 1e5])
    aw = gs.trace_adaptive(np.full(3, 1e-15), 1 / bw, tol=1e-15, hmax=0.01)["phi"] - np.pi
    for bi, ai in zip(bw, aw):
        # Relative difference from 4m/b must itself be the known next order.
        second = 4 / bi + 15 * np.pi / 4 / bi ** 2
        out.append(row(f"weak field b={bi:g}: alpha / (4m/b + 15 pi m^2/4b^2)", ai / second, 1,
                       abs(ai / second - 1), 1e-4, ".8f"))
    return "Deflection angle vs independent quadrature, and weak-field limit", out


def convergence_table():
    b = np.array([5.5])
    ref = gs.deflection_quadrature(b)[0]
    rows, prev = [], None
    for h in (0.2, 0.1, 0.05, 0.025, 0.0125):
        s = gs.trace_fixed(np.array([1e-15]), 1 / b, h)
        e = abs(s["phi"][0] - np.pi - ref)
        rows.append((h, e, s["drift"][0], np.log2(prev / e) if prev else None))
        prev = e
    return rows


def t_convergence(rows):
    p = np.mean([r[3] for r in rows[2:4]])
    return "RK4 convergence", [row("observed order (h = 0.1 to 0.025)", p, 4, abs(p - 4), 0.35, ".3f")]


def t_conservation():
    b = np.concatenate([np.linspace(0.5, 5.19, 60), np.linspace(5.2, 40, 140)])
    s = gs.trace_adaptive(*gs.initial_conditions(60.0, b), tol=1e-11)
    out = [row("Binet: max relative drift of (E/L)^2, 200 rays", s["drift"].max(), 0, s["drift"].max(), 1e-7)]
    rng = np.random.default_rng(1)
    n = 200
    x = np.tile(np.array([[59.0], [0], [11.0]]), (1, n))
    aim = np.vstack([np.zeros(n), rng.uniform(-14, 14, n), rng.uniform(-14, 14, n)])
    for a in (0.0, 0.9):
        p = gs.kerr_null_momentum(x, aim - x, a)
        k = gs.kerr_trace(x, p, a, quality=0.02, track=True)
        esc = k["status"] == gs.ESCAPED
        for lab, d in zip(("|H| (null condition)", "Lz", "Carter Q"), k["drift"][:, esc].max(1)):
            out.append(row(f"Kerr-Schild a={a:g}: max drift of {lab}, {esc.sum()} escaping rays",
                           d, 0, d, 1e-3))
    return "Conservation of energy and angular momentum", out


def t_disk():
    r = np.linspace(6, 40, 5001)
    om = BH.omega(r)
    mono = np.all(np.diff(om) < 0)
    out = [row("Omega(r) strictly decreasing on 6m..40m", float(mono), 1, float(not mono), 0),
           row("Omega(6)/Omega(40)", om[0] / om[-1], (40 / 6) ** 1.5, abs(om[0] / om[-1] - (40 / 6) ** 1.5), 1e-10)]
    T = ad.temperature_profile(np.linspace(6, 40, 2000001))
    rp = np.linspace(6, 40, 2000001)[T.argmax()]
    out += [row("T peak radius / r_in", rp / 6, 49 / 36, abs(rp / 6 - 49 / 36), 1e-4),
            row("T(r_in)/T_peak", T[0], 0, abs(T[0]), 1e-12),
            row("T maximum (normalised)", T.max(), 1, abs(T.max() - 1), 1e-10)]
    far = ad.temperature_profile(np.array([1e8, 2e8]))
    sl = np.log2(far[1] / far[0])
    out.append(row("far-field slope dlnT/dlnr", sl, -0.75, abs(sl + 0.75), 1e-4))
    return "Disk rotation and temperature (tests 6-7)", out


def t_relativity():
    r = np.linspace(2.001, 100, 5000)
    z = 1 / rel.g_static(r) - 1
    mono = np.all(np.diff(z) < 0)
    out = [row("redshift z grows monotonically toward the horizon", float(mono), 1, float(not mono), 0)]
    r = np.linspace(6, 40, 50)[:, None]
    lz = np.linspace(-1, 1, 41)[None] * r / BH.lapse(r)
    a = rel.g_covariant(r, lz)
    b = rel.g_local(r, rel.cos_alpha_from_lz(r, lz))
    e = np.abs(a / b - 1).max()
    out.append(row("covariant g = local-frame g, max relative difference", e, 0, e, 1e-12))
    gp, gm = rel.g_local(8.0, .95), rel.g_local(8.0, -.95)
    out.append(row("g approaching side, r=8m, cos a=+0.95 (> g receding)", gp, gp, float(gp <= gm), 0))
    out.append(row("g receding side, r=8m, cos a=-0.95", gm, gm, float(gm >= gp), 0))
    g, T = 0.63, 1e5
    nu = np.linspace(1e13, 6e16, 400001)
    lhs = rel.specific_intensity(ad.planck(nu / g, T), g)
    e = np.abs(lhs / ad.planck(nu, g * T) - 1).max()
    out.append(row("g^3 B(nu/g, T) = B(nu, gT)", e, 0, e, 1e-9))
    q = np.trapezoid(lhs, nu) / np.trapezoid(ad.planck(nu, T), nu)
    out.append(row("integrating g^3 I_nu gives g^4 I", q, g ** 4, abs(q / g ** 4 - 1), 1e-3))
    v = BH.beta_local(6.0)
    out.append(row("local orbital speed at ISCO (Newtonian would be 0.408)", v, 0.5, abs(v - .5), 1e-12))
    return "Redshift and Doppler (tests 8-9)", out


def t_kerr():
    out = [row("ISCO a=0", bp.kerr_isco(0.0), 6, abs(bp.kerr_isco(0.0) - 6), 1e-12),
           row("ISCO a=1 retrograde", bp.kerr_isco(1.0, False), 9, abs(bp.kerr_isco(1.0, False) - 9), 1e-9)]
    for a, pro in ((0.0, True), (0.9, True), (0.9, False)):
        n, e = gs.kerr_critical_bisect(a, pro), bp.kerr_critical_impact(a, pro)
        out.append(row(f"critical Lz/E a={a:g} {'prograde' if pro else 'retrograde'} (traced vs analytic)",
                       n, e, abs(n - e), 1e-3))
    # Frame dragging: photon with Lz = 0 must acquire phi in the direction of spin.
    a = 0.9
    x = np.array([[50.0], [0.0], [0.0]])
    p = gs.kerr_null_momentum(x, np.array([[-1.0], [0.0], [0.0]]), a)
    dx, _ = gs.kerr_rhs(x, p, a)
    for z in (6.0, 3.0):
        # dphi/dt of a zero-Lz observer from the Kerr-Schild metric itself.
        X = np.array([[z], [0.0], [0.0]])
        rr, f, k, *_ = gs._ks(X, a)
        w = -(f * k[1] * z) / (z * z * (1 + f * k[1] ** 2))
        out.append(row(f"frame dragging at x={z:g}m, a=0.9 (metric vs formula)", w[0],
                       bp.kerr_frame_dragging(rr[0], a),
                       abs(w[0] - bp.kerr_frame_dragging(rr[0], a)), 1e-12))
    return "Kerr extension (advanced mode, Python solver only)", out


def shadow_solver_comparison():
    """Error of the shader stepping against the reference, on camera-like rays."""
    b = np.concatenate([np.linspace(3, 5.19, 100), np.linspace(5.21, 45, 900)])
    u, w = gs.initial_conditions(60.0, b)
    ref = gs.trace_adaptive(u, w, tol=1e-12)
    s = gs.shader_scheme(u, w, np.full_like(b, 1e9), n_cross=1)
    agree = np.mean(s["status"] == ref["status"])
    e = np.abs(s["phi"] - ref["phi"])[ref["status"] == gs.ESCAPED]
    return "Shader stepping scheme vs reference solver (Python replica, float32)", [
        row("captured/escaped classification agreement", agree, 1, 1 - agree, 0),
        row("max exit-angle error, b >= 5.21m [rad]", e.max(), 0, e.max(), 1e-3),
        row("median exit-angle error [rad]", np.median(e), 0, np.median(e), 1e-4)]


def main():
    t0 = time.time()
    conv = convergence_table()
    tests = [t_radii, t_critical, t_deflection, lambda: t_convergence(conv), t_conservation,
             t_disk, t_relativity, shadow_solver_comparison, t_kerr]
    with ThreadPoolExecutor(4) as ex:
        groups = list(ex.map(lambda f: f(), tests))
    sj = DOC / "shader_validation.json"
    shader = json.loads(sj.read_text(encoding="utf-8")) if sj.exists() else None
    if shader:
        groups.append(("Actual Cycles/OSL shader, measured from rendered 32-bit EXR frames", shader["rows"]))
    total = sum(len(g[1]) for g in groups)
    bad = [r for g in groups for r in g[1] if not r["ok"]]
    L = ["# Validation report", "",
         f"Generated by `physics/physics_validation.py` on {time.strftime('%Y-%m-%d %H:%M')} "
         f"(Python {platform.python_version()}, NumPy {np.__version__}, {time.time()-t0:.1f} s).", "",
         f"**{total - len(bad)} of {total} checks passed.** Units: G = c = M = 1.", ""]
    if not shader:
        L += ["The rendered-shader check has NOT been run (`rendering/validate_shader.py`).", ""]
    for name, rows in groups:
        L += [f"## {name}", "", "| Check | Measured | Expected | Error | Tolerance | Result |",
              "|---|---|---|---|---|---|"]
        L += [f"| {r['name'].replace('|', chr(92)+'|')} | {r['value']} | {r['expected']} | {r['error']} | {r['tol']} | "
              f"{'pass' if r['ok'] else '**FAIL**'} |" for r in rows] + [""]
        if name == "RK4 convergence":
            L += ["Deflection error at b = 5.5m for fixed RK4 steps, against quadrature:", "",
                  "| Step (rad) | Error (rad) | Max drift of (E/L)^2 | Observed order |", "|---|---|---|---|"]
            L += [f"| {h:g} | {e:.2e} | {d:.2e} | {'' if o is None else f'{o:.2f}'} |" for h, e, d, o in conv] + [""]
    if shader:
        L += ["Shader run: " + shader["info"], ""]
    L += ["## What this does not validate", "",
          "- Turbulence is a phenomenological noise model advected by the orbital law, not MHD; "
          "there is no physical reference to test it against.",
          "- Display colour and brightness use a documented artistic mapping (see PHYSICS_DOCUMENTATION.md).",
          "- The Kerr solver is tested in Python only. The rendered film is Schwarzschild.", ""]
    DOC.mkdir(exist_ok=True)
    (DOC / "VALIDATION_REPORT.md").write_text("\n".join(L), encoding="utf-8")
    for name, rows in groups:
        print(name)
        for r in rows:
            print("  ", "ok  " if r["ok"] else "FAIL", r["name"], r["value"], "err", r["error"])
    for r in conv:
        print("   conv", r)
    print(f"{total-len(bad)}/{total} passed in {time.time()-t0:.1f}s")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
