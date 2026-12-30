"""Render stills or the animation, then encode the MP4.

    blender -b blender/black_hole_scene.blend -P rendering/render_animation.py -- [options]

    --mode SCIENTIFIC|PREVIEW   --quality final|preview
    --still N[,N...]            render frames to rendering/previews/
    --frames A-B                render only part of the animation (resumable)
    --scale PCT --samples N     overrides
    --encode-only               only build output/blackhole_animation.mp4
"""
import argparse
import os
import sys
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "rendering"), str(ROOT / "physics")]
import compositor_setup as comp          # noqa: E402
from blackhole_physics import load_config  # noqa: E402

FRAMES = ROOT / "output" / "frames"


def encode(cfg, out):
    """Encode the PNG sequence with Blender's FFmpeg (H.264, yuv420p)."""
    files = sorted(FRAMES.glob("frame_????.png"))
    n = round(cfg["animation"]["duration_seconds"] * cfg["animation"]["fps"])
    if len(files) != n:
        raise SystemExit(f"expected {n} frames, found {len(files)}: not encoding an incomplete film")
    sc = bpy.data.scenes.new("ENCODE")
    r = sc.render
    r.resolution_x, r.resolution_y, r.fps = cfg["render"]["width"], cfg["render"]["height"], cfg["animation"]["fps"]
    # Frames are already display-referred: no second view transform.
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    ed = sc.sequence_editor_create()
    st = ed.strips.new_image("frames", str(files[0]), 1, 1)
    for f in files[1:]:
        st.elements.append(f.name)
    st.frame_final_duration = n
    sc.frame_start, sc.frame_end = 1, n
    im = r.image_settings
    im.media_type = "VIDEO"
    im.file_format = "FFMPEG"
    r.ffmpeg.format, r.ffmpeg.codec = "MPEG4", "H264"
    r.ffmpeg.constant_rate_factor, r.ffmpeg.ffmpeg_preset = "HIGH", "GOOD"
    r.ffmpeg.gopsize = 15
    r.use_file_extension = False
    r.filepath = str(out)
    bpy.ops.render.render(animation=True, scene=sc.name)
    print("encoded", out, out.stat().st_size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="SCIENTIFIC", choices=comp.MODES)
    ap.add_argument("--quality", default="final", choices=("final", "preview"))
    ap.add_argument("--still")
    ap.add_argument("--frames")
    ap.add_argument("--scale", type=int)
    ap.add_argument("--samples", type=int)
    ap.add_argument("--tag", default="")
    ap.add_argument("--frames-dir", help="write frames elsewhere (tests)")
    ap.add_argument("--encode-only", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    cfg = load_config()
    mp4 = ROOT / "output" / "blackhole_animation.mp4"
    if a.encode_only:
        return encode(cfg, mp4)
    sc = bpy.context.scene
    print("device:", comp.setup_gpu())
    comp.set_mode(sc, a.mode)
    prev = a.quality == "preview"
    sc.cycles.samples = a.samples or cfg["render"]["preview_samples" if prev else "final_samples"]
    sc.cycles.use_denoising = a.mode == "PREVIEW"
    sc.render.resolution_percentage = a.scale or (50 if prev else 100)
    if a.still:
        for f in map(int, a.still.split(",")):
            t = time.time()
            sc.frame_set(f)
            sc.render.filepath = str(ROOT / "rendering" / "previews" / f"{a.mode.lower()}_{a.tag}{f:04d}.png")
            bpy.ops.render.render(write_still=True)
            print(f"STILL {f} {time.time()-t:.1f}s", flush=True)
        return
    lo, hi = map(int, a.frames.split("-")) if a.frames else (sc.frame_start, sc.frame_end)
    frames = Path(a.frames_dir) if a.frames_dir else FRAMES
    frames.mkdir(parents=True, exist_ok=True)
    t0, done = time.time(), 0
    for f in range(lo, hi + 1):
        out = frames / f"frame_{f:04d}.png"
        if out.exists():                       # resume after an interruption
            continue
        sc.frame_set(f)
        tmp = frames / f"tmp_{f:04d}.png"
        sc.render.filepath = str(tmp)
        bpy.ops.render.render(write_still=True)
        os.replace(tmp, out)
        done += 1
        print(f"FRAME {f} avg {(time.time()-t0)/done:.2f}s", flush=True)


if __name__ == "__main__":
    main()
