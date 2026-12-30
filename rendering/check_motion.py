"""Measure smoothness of a rendered frame sequence (no scene needed).

    blender -b --factory-startup -P rendering/check_motion.py -- [frames_dir]

Reports brightness jumps, frame-to-frame change and its second difference
(sudden jumps or flicker show up as spikes), clipped pixels, missing frames.
"""
import json
import sys
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
folder = Path(args[0]) if args else ROOT / "output" / "frames"
files = sorted(folder.glob("frame_????.png"))
prev, mean, diff, clip, black, sizes = None, [], [], [], [], set()
for f in files:
    im = bpy.data.images.load(str(f))
    w, h = im.size
    sizes.add((w, h))
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    k = max(1, w // 480)
    y = px.reshape(h, w, 4)[..., :3].mean(-1)
    y = y[:h // k * k, :w // k * k].reshape(h // k, k, w // k, k).mean((1, 3))
    mean.append(float(y.mean()))
    clip.append(float((y > 0.995).mean()))
    c = y[int(.40 * y.shape[0]):int(.47 * y.shape[0]), int(.48 * y.shape[1]):int(.52 * y.shape[1])]
    black.append(float(y[int(.55 * y.shape[0]):int(.62 * y.shape[0]), int(.48 * y.shape[1]):int(.52 * y.shape[1])].max()))
    if prev is not None:
        diff.append(float(np.abs(y - prev).mean()))
    prev = y
mean, diff = np.array(mean), np.array(diff)
med = np.array([np.median(diff[max(0, i - 7):i + 8]) for i in range(len(diff))])
out = dict(frames=len(files), sizes=sorted(sizes),
           max_brightness_step_pct=float(100 * np.abs(np.diff(mean) / mean[:-1]).max()),
           max_change_vs_local_median=float((diff / med).max()),
           frame_of_max=int((diff / med).argmax() + 2),
           min_change=float(diff.min()), max_change=float(diff.max()),
           max_clipped_pct=100 * max(clip), max_shadow_centre_value=max(black))
print("MOTION", json.dumps(out))
