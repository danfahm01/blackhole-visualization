"""Measure the real Cycles/OSL shader and compare it with the reference solver.

    blender -b blender/black_hole_scene.blend -P rendering/validate_shader.py

The shader is rendered in diagnostic modes to 32-bit EXR at 1 sample/pixel:
  1  ray direction   2  (exit angle, status, steps)   3  (r at crossings 1, 2; g)
Same seed -> same sub-pixel jitter, so mode 1 gives the exact ray behind each
pixel of modes 2 and 3.  Results go to documentation/shader_validation.json.
"""
import json
import sys
import tempfile
import time
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "rendering"), str(ROOT / "physics")]
import compositor_setup as comp                 # noqa: E402
import geodesic_solver as gs                    # noqa: E402
import relativistic_effects as rel              # noqa: E402

W, H, FRAME = 640, 360, 240
sc = bpy.context.scene
device = comp.setup_gpu()
comp.set_mode(sc, "SCIENTIFIC")
sc.frame_set(FRAME)
r = sc.render
r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
r.use_compositing = False
sc.cycles.samples, sc.cycles.use_adaptive_sampling = 1, False
r.image_settings.file_format = "OPEN_EXR"
r.image_settings.color_mode, r.image_settings.color_depth = "RGB", "32"
osl = bpy.data.materials["M_Geodesic_Lensing"].node_tree.nodes["Geodesic_Lensing"]


def grab(mode):
    osl.inputs["Diagnostic"].default_value = mode
    path = Path(tempfile.gettempdir()) / f"bh_diag_{mode}.exr"
    r.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(str(path))
    im.colorspace_settings.name = "Non-Color"
    px = np.empty(W * H * 4, np.float32)
    im.pixels.foreach_get(px)
    path.unlink()
    return px.reshape(-1, 4)[:, :3].astype(float)


t0 = time.time()
d = grab(1) - 2.0
res, hit = grab(2), grab(3)
d /= np.linalg.norm(d, axis=1, keepdims=True)

scale = osl.inputs["UnitsPerM"].default_value
C = np.array(sc.camera.matrix_world.translation) / scale
r0 = np.linalg.norm(C)
er = C / r0
cpsi = d @ er
tang = d - cpsi[:, None] * er
spsi = np.linalg.norm(tang, axis=1)
e2 = tang / spsi[:, None]
lapse = np.sqrt(1 - 2 / r0)
b = r0 * spsi / lapse
u0, w0 = np.full_like(b, 1 / r0), -cpsi / spsi / r0 * lapse
bc = 3 * np.sqrt(3)

ref = gs.trace_adaptive(u0, w0, tol=1e-11)
phi_gpu, status = res[:, 0], res[:, 1].round().astype(int)

# First crossing radius: adaptive reference stopped at the crossing angle.
phic = np.arctan2(-er[2], e2[:, 2])
phic = np.where(phic <= 1e-6, phic + np.pi, phic)
uu, ww, ph = u0.copy(), w0.copy(), np.zeros_like(b)
alive = np.ones(b.shape, bool)
for _ in range(20000):
    i = np.flatnonzero(alive & (ph < phic - 1e-13))
    if not i.size:
        break
    h = np.minimum(np.minimum(0.02, 0.002 / (np.abs(ww[i]) + 1e-6)), phic[i] - ph[i])
    uu[i], ww[i] = gs.rk4_step(uu[i], ww[i], h)
    ph[i] += h
    alive[i[(uu[i] <= 0) | (uu[i] >= 0.5)]] = False
r_ref = np.where(alive, 1 / uu, 0.0)
lz = -b * (er[0] * e2[:, 1] - er[1] * e2[:, 0])
on = alive & (r_ref > 6.01) & (r_ref < 39.9)
# g is recorded at the first crossing; the shader stops at none in this mode.
with np.errstate(all="ignore"):
    g_ref = rel.g_covariant(r_ref, lz, r_obs=r0)

far = np.abs(b - bc) > 0.02
esc = (ref["status"] == gs.ESCAPED) & far & (status == 1)
mism = (status != ref["status"]) & (np.abs(b - bc) > 1e-3)
cap, out = b[status == 0], b[status == 1]
edge = 0.5 * (cap.max() + out[out > cap.max() - 0.2].min())
e_phi = np.abs(phi_gpu - ref["phi"])[esc]
e_r = np.abs(hit[:, 0] / np.where(on, r_ref, 1) - 1)[on]
e_g = np.abs(hit[:, 2] / np.where(on, g_ref, 1) - 1)[on]
second = np.mean((hit[:, 1] > 6) & (hit[:, 1] < 40))


def row(name, value, expected, error, tol, fmt=".6g"):
    return dict(name=name, value=format(value, fmt), expected=format(expected, fmt),
                error=f"{error:.2e}", tol=f"{tol:.0e}", ok=bool(error <= tol))


rows = [
    row("critical impact parameter from captured/escaped pixels", edge, bc, abs(edge - bc), 2e-2),
    row("pixels misclassified captured/escaped", mism.sum(), 0, float(mism.sum()), 0),
    row(f"exit angle, 99.9th percentile error over {esc.sum()} rays [rad]", np.percentile(e_phi, 99.9), 0,
        np.percentile(e_phi, 99.9), 1e-3),
    row(f"disk hit radius, 99.9th percentile relative error over {on.sum()} rays", np.percentile(e_r, 99.9), 0,
        np.percentile(e_r, 99.9), 1e-3),
    row("frequency shift g, 99.9th percentile relative error", np.percentile(e_g, 99.9), 0,
        np.percentile(e_g, 99.9), 1e-3),
    row("fraction of pixels whose ray meets the disk at its 2nd crossing (> 0)", second, second, float(second <= 0), 0),
]
info = (f"Blender {bpy.app.version_string}, {device}, {W}x{H}, frame {FRAME}, camera at r = {r0:.2f}m; "
        f"observed g on the disk {hit[on, 2].min():.3f} to {hit[on, 2].max():.3f}; "
        f"max RK4 steps {int(res[:, 2].max())}; largest single errors: exit angle {e_phi.max():.1e} rad, "
        f"hit radius {e_r.max():.1e}, g {e_g.max():.1e}.")
(ROOT / "documentation" / "shader_validation.json").write_text(
    json.dumps(dict(rows=rows, info=info), indent=1), encoding="utf-8")
for x in rows:
    print("  ", "ok  " if x["ok"] else "FAIL", x["name"], x["value"], "err", x["error"])
print(info, f"{time.time()-t0:.1f}s")
sys.exit(0 if all(x["ok"] for x in rows) else 1)
