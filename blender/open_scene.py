"""Open the scene ready to use: GPU on, camera view, Rendered viewport.

    blender blender/black_hole_scene.blend -P blender/open_scene.py
"""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rendering"))
import compositor_setup as comp          # noqa: E402

print("device:", comp.setup_gpu())
views = 0
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == "VIEW_3D":
                space.shading.type = "RENDERED"
                if space.region_3d:
                    space.region_3d.view_perspective = "CAMERA"
                views += 1
print("3D views set to Rendered:", views)
