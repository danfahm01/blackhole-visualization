"""Colour management, bloom, output format, and mode switching (Blender 5.x)."""
import bpy

MODES = ("SCIENTIFIC", "PREVIEW")


def set_mode(scene, mode):
    """Choose which view layer is rendered and composited."""
    assert mode in MODES, mode
    for vl in scene.view_layers:
        vl.use = vl.name == mode
    if scene.compositing_node_group:
        for n in scene.compositing_node_group.nodes:
            if n.type == "R_LAYERS":
                n.layer = mode
    scene["bh_mode"] = mode


def setup_colour(scene, cfg):
    vs = scene.view_settings
    vs.view_transform = "AgX"
    vs.look = cfg["look"]
    vs.exposure = cfg["exposure"]
    vs.gamma = 1.0


def setup_compositor(scene, cfg):
    """Render layers -> moderate bloom -> output."""
    tree = bpy.data.node_groups.new("BH_Compositor", "CompositorNodeTree")
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = tree.nodes.new("CompositorNodeRLayers")
    rl.scene, rl.layer = scene, "SCIENTIFIC"
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.name = "Atmospheric_Glow"
    for key, val in {"Type": "Bloom", "Quality": "High",
                     "Threshold": cfg["glare_threshold"], "Smoothness": 0.5,
                     "Strength": cfg["glare_strength"], "Size": cfg["glare_size"]}.items():
        glare.inputs[key].default_value = val
    out = tree.nodes.new("NodeGroupOutput")
    rl.location, glare.location, out.location = (-300, 0), (0, 0), (300, 0)
    tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = tree
    scene.render.use_compositing = True
    return glare


def setup_gpu():
    """OptiX, then CUDA, then CPU.  Returns the device type used."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for d in prefs.devices:
                d.use = d.type == kind
            # Cycles runs OSL on the GPU only through OptiX.
            if kind == "OPTIX":
                bpy.context.scene.cycles.device = "GPU"
                return kind
    bpy.context.scene.cycles.device = "CPU"
    return "CPU"
