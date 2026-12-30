"""Build black_hole_scene.blend from config.json.

    blender -b --factory-startup -P blender/build_scene.py

Two view layers share one camera:
  SCIENTIFIC  the lens dome, whose OSL shader integrates null geodesics
  PREVIEW     ordinary meshes and Geometry Nodes in flat space (NO lensing)
"""
import sys
from math import pi, radians
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
for sub in ("physics", "rendering"):
    sys.path.insert(0, str(ROOT / sub))
import accretion_disk as ad              # noqa: E402
import blackhole_physics as bp           # noqa: E402
import compositor_setup as comp          # noqa: E402

HIERARCHY = {
    "BLACK_HOLE_CORE": [], "ACCRETION_DISK": [], "RELATIVISTIC_EFFECTS": [],
    "SPACE_ENVIRONMENT": [], "CAMERA_SYSTEM": [], "LIGHTING_SYSTEM": []}
FLAT_ONLY = ("BLACK_HOLE_CORE", "ACCRETION_DISK", "SPACE_ENVIRONMENT")


# ------------------------------------------------------------------ helpers
class Graph:
    """Small wrapper that keeps node-building code readable."""

    def __init__(self, tree):
        self.t = tree
        self.x = 0

    def node(self, kind, **props):
        n = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (self.x % 2400, -(self.x // 2400) * 320)
        self.x += 180
        return n

    def put(self, socket, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, socket)
        else:
            socket.default_value = v

    def m(self, op, *args, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, a in enumerate(args):
            self.put(n.inputs[i], a)
        return n.outputs[0]

    def xyz(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        for i, a in enumerate((x, y, z)):
            self.put(n.inputs[i], a)
        return n.outputs[0]


def new_object(name, data, coll):
    ob = bpy.data.objects.new(name, data)
    bpy.data.collections[coll].objects.link(ob)
    return ob


def empty(name, coll, size=1.0, kind="PLAIN_AXES", **props):
    ob = new_object(name, None, coll)
    ob.empty_display_size, ob.empty_display_type = size, kind
    for k, v in props.items():
        ob[k] = v
    return ob


def sphere(name, coll, radius, u=96, v=48):
    import bmesh
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=radius)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    return new_object(name, me, coll)


def circle(name, coll, radius):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("NURBS")
    sp.points.add(63)
    from math import cos, sin
    for i, p in enumerate(sp.points):
        p.co = (radius * cos(2 * pi * i / 64), radius * sin(2 * pi * i / 64), 0, 1)
    sp.use_cyclic_u = True
    return new_object(name, cu, coll)


def drive(target, path, expr, index=-1, **variables):
    """variables: name=(id, data_path) or name=(object, 'LOC_X')."""
    d = target.driver_add(path, index) if index >= 0 else target.driver_add(path)
    d = d.driver
    d.type = "SCRIPTED"
    for name, (idb, dp) in variables.items():
        v = d.variables.new()
        v.name = name
        if dp.startswith("LOC_"):
            v.type = "TRANSFORMS"
            v.targets[0].id = idb
            v.targets[0].transform_type = dp
            v.targets[0].transform_space = "WORLD_SPACE"
        else:
            if isinstance(idb, bpy.types.Scene):
                v.targets[0].id_type = "SCENE"
            v.targets[0].id = idb
            v.targets[0].data_path = dp
    d.expression = expr


def material(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    mat.cycles.emission_sampling = "NONE"
    return mat, Graph(mat.node_tree)


# ------------------------------------------------------- scientific material
def lens_material(cfg, scale):
    mat, g = material("M_Geodesic_Lensing")
    d, t, e, s = cfg["disk"], cfg["time"], cfg["effects"], cfg["solver"]
    src = (ROOT / "blender" / "geodesic_lensing.osl").read_text(encoding="utf-8")
    lut = ", ".join("color(%.6f, %.6f, %.6f)" % tuple(c) for c in ad.colour_lut())
    text = bpy.data.texts.new("geodesic_lensing.osl")
    text.write(src.replace("/*@LUT@*/", lut))
    n = g.node("ShaderNodeScript", mode="INTERNAL")
    n.name = "Geodesic_Lensing"
    n.script = text
    if "Color" not in n.outputs:
        raise RuntimeError("OSL shader failed to compile")
    values = dict(
        UnitsPerM=scale, RInner=d["r_inner"], ROuter=d["r_outer"],
        OpticalDepth=d["optical_depth"], ScaleHeight=d["scale_height"],
        Turbulence=d["turbulence_strength"], Hotspots=d["hotspot_strength"],
        EddyLifetime=t["eddy_lifetime_m"], PreShear=t["pre_shear_m"], Seed=float(d["seed"]),
        PeakKelvin=d["display_peak_temperature_K"], TempExponent=d["display_temperature_exponent"],
        IntensityExponent=d["display_intensity_exponent"],
        MaxDPhi=s["max_dphi"], MaxDU=s["max_du"], MaxSteps=s["max_steps"], Diagnostic=0)
    for k, v in values.items():
        n.inputs[k].default_value = v
    em = g.node("ShaderNodeEmission")
    out = g.node("ShaderNodeOutputMaterial")
    g.put(em.inputs["Color"], n.outputs["Color"])
    g.put(out.inputs["Surface"], em.outputs[0])
    return mat, n


# ---------------------------------------------------------- preview materials
def flat_disk_group(cfg, ctrl):
    """T(r) -> ColorRamp of Planck colours, with special-relativistic Doppler
    from the straight view ray.  Preview only."""
    d = cfg["disk"]
    tree = bpy.data.node_groups.new("NG_Flat_Disk", "ShaderNodeTree")
    for nm, kind, io in (("Time", "NodeSocketFloat", "INPUT"), ("Noise", "NodeSocketFloat", "INPUT"),
                         ("Color", "NodeSocketColor", "OUTPUT"), ("Strength", "NodeSocketFloat", "OUTPUT"),
                         ("Alpha", "NodeSocketFloat", "OUTPUT")):
        tree.interface.new_socket(nm, in_out=io, socket_type=kind)
    g = Graph(tree)
    gi, go = g.node("NodeGroupInput"), g.node("NodeGroupOutput")
    geo = g.node("ShaderNodeNewGeometry")
    sep = g.node("ShaderNodeSeparateXYZ")
    g.put(sep.inputs[0], geo.outputs["Position"])
    s = cfg["black_hole"]["blender_units_per_m"]
    x, y = g.m("DIVIDE", sep.outputs[0], s), g.m("DIVIDE", sep.outputs[1], s)
    r = g.m("MAXIMUM", g.m("SQRT", g.m("ADD", g.m("MULTIPLY", x, x), g.m("MULTIPLY", y, y))), d["r_inner"] * 1.0001)
    q = g.m("SQRT", g.m("DIVIDE", d["r_inner"], r))
    T = g.m("DIVIDE", g.m("MULTIPLY", g.m("POWER", q, 1.5),
                          g.m("POWER", g.m("SUBTRACT", 1.0, q), 0.25)), ad.PROFILE_PEAK)
    om = g.m("POWER", r, -1.5)
    # Doppler: 1/(1 - v.n), v = Omega z x r, n = direction to camera
    v = g.xyz(g.m("MULTIPLY", g.m("MULTIPLY", y, om), -1.0), g.m("MULTIPLY", x, om), 0.0)
    dot = g.node("ShaderNodeVectorMath", operation="DOT_PRODUCT")
    g.put(dot.inputs[0], v)
    g.put(dot.inputs[1], geo.outputs["Incoming"])
    gf = g.m("DIVIDE", g.m("SQRT", g.m("SUBTRACT", 1.0, g.m("DIVIDE", 3.0, r))),
             g.m("SUBTRACT", 1.0, dot.outputs["Value"]))
    # Turbulence follows theta0 = theta - Omega t.
    a = g.m("SUBTRACT", g.m("ARCTAN2", y, x), g.m("MULTIPLY", om, g.m("ADD", gi.outputs["Time"], cfg["time"]["pre_shear_m"])))
    nz = g.node("ShaderNodeTexNoise", noise_dimensions="3D")
    g.put(nz.inputs["Vector"], g.xyz(g.m("MULTIPLY", g.m("COSINE", a), 3.0), g.m("MULTIPLY", g.m("SINE", a), 3.0),
                                      g.m("MULTIPLY", g.m("LOGARITHM", r, 2.718282), 12.0)))
    nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value = 1.0, 6.0
    fac = nz.outputs[0]
    Tobs = g.m("MULTIPLY", g.m("MULTIPLY", T, gf), g.m("ADD", 0.85, g.m("MULTIPLY", fac, 0.3)))
    ramp = g.node("ShaderNodeValToRGB")
    # Ramp position is T_obs/T_peak from 0 to 1.6.
    cr = ramp.color_ramp
    stops = [i / 9 for i in range(10)]
    cols = ad.blackbody_rgb([max(ad.display_temperature(p * 1.6, d["display_peak_temperature_K"],
                                                         d["display_temperature_exponent"]), 900) for p in stops])
    while len(cr.elements) < len(stops):
        cr.elements.new(0.5)
    for el, p, c in zip(cr.elements, stops, cols):
        el.position, el.color = p, (*c, 1)
    g.put(ramp.inputs[0], g.m("DIVIDE", Tobs, 1.6))
    env = g.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    for i, val in enumerate((r, d["r_outer"], 0.45 * d["r_outer"], 0.0, 1.0)):
        g.put(env.inputs[i], val)
    dens = g.m("POWER", g.m("MULTIPLY", fac, 1.9), g.m("MULTIPLY", gi.outputs["Noise"], 3.0))
    g.put(go.inputs["Color"], ramp.outputs[0])
    g.put(go.inputs["Strength"], g.m("MULTIPLY", g.m("POWER", Tobs, 4 * d["display_intensity_exponent"]), d["emission_gain"]))
    g.put(go.inputs["Alpha"], g.m("MULTIPLY", env.outputs[0], dens, clamp=True))
    return tree


def flat_disk_material(name, group, noise, alpha, ctrl_time):
    mat, g = material(name)
    ng = g.node("ShaderNodeGroup")
    ng.node_tree = group
    ng.inputs["Noise"].default_value = noise
    ctrl_time(ng.inputs["Time"])
    em, tr, mix = g.node("ShaderNodeEmission"), g.node("ShaderNodeBsdfTransparent"), g.node("ShaderNodeMixShader")
    g.put(em.inputs["Color"], ng.outputs["Color"])
    g.put(em.inputs["Strength"], ng.outputs["Strength"])
    g.put(mix.inputs[0], g.m("MULTIPLY", ng.outputs["Alpha"], alpha))
    g.put(mix.inputs[1], tr.outputs[0])
    g.put(mix.inputs[2], em.outputs[0])
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], mix.outputs[0])
    return mat


def horizon_material():
    mat, g = material("M_Event_Horizon")
    b = g.node("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = (0, 0, 0, 1)
    b.inputs["Specular IOR Level"].default_value = 0.0
    b.inputs["Roughness"].default_value = 1.0
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], b.outputs[0])
    return mat


def atmosphere_material(cfg):
    mat, g = material("M_Volumetric_Atmosphere")
    s, d = cfg["black_hole"]["blender_units_per_m"], cfg["disk"]
    geo, sep = g.node("ShaderNodeNewGeometry"), g.node("ShaderNodeSeparateXYZ")
    g.put(sep.inputs[0], geo.outputs["Position"])
    x, y, z = (g.m("DIVIDE", o, s) for o in sep.outputs)
    r = g.m("MAXIMUM", g.m("SQRT", g.m("ADD", g.m("MULTIPLY", x, x), g.m("MULTIPLY", y, y))), 1.0)
    h = g.m("DIVIDE", z, g.m("MULTIPLY", r, d["scale_height"]))
    dens = g.m("MULTIPLY", g.m("EXPONENT", g.m("MULTIPLY", g.m("MULTIPLY", h, h), -1.0)),
               g.m("MULTIPLY", g.m("POWER", r, -2.0), g.m("GREATER_THAN", r, d["r_inner"])))
    em = g.node("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*ad.blackbody_rgb([2600])[0], 1)
    g.put(em.inputs["Strength"], g.m("MULTIPLY", dens, 1.2))
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Volume"], em.outputs[0])
    return mat


def starfield_material(stars, nebula):
    mat, g = material("M_Starfield")
    tc = g.node("ShaderNodeTexCoord")
    col = None
    for scale, thr in ((220.0, 0.045), (420.0, 0.06)):
        v = g.node("ShaderNodeTexVoronoi")
        g.put(v.inputs["Vector"], tc.outputs["Normal"])
        v.inputs["Scale"].default_value = scale
        mr = g.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        for i, val in enumerate((v.outputs["Distance"], thr * 2.2, 0.0, 0.0, 1.0)):
            g.put(mr.inputs[i], val)
        sp = g.node("ShaderNodeSeparateColor")
        g.put(sp.inputs[0], v.outputs["Color"])
        f = g.m("MULTIPLY", mr.outputs[0], g.m("MULTIPLY", g.m("POWER", sp.outputs[0], 8.0), 4.0))
        col = f if col is None else g.m("ADD", col, f)
    noise = g.node("ShaderNodeTexNoise")
    g.put(noise.inputs["Vector"], tc.outputs["Normal"])
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 2.5, 6.0
    e1, e2, add = g.node("ShaderNodeEmission"), g.node("ShaderNodeEmission"), g.node("ShaderNodeAddShader")
    sv, nv = g.node("ShaderNodeValue"), g.node("ShaderNodeValue")
    drive(sv.outputs[0], "default_value", "v", v=(stars, '["intensity"]'))
    drive(nv.outputs[0], "default_value", "v", v=(nebula, '["intensity"]'))
    g.put(e1.inputs["Strength"], g.m("MULTIPLY", col, sv.outputs[0]))
    e2.inputs["Color"].default_value = (0.35, 0.5, 1.0, 1)
    g.put(e2.inputs["Strength"], g.m("MULTIPLY", g.m("POWER", noise.outputs[0], 6.0), g.m("MULTIPLY", nv.outputs[0], 0.08)))
    g.put(add.inputs[0], e1.outputs[0])
    g.put(add.inputs[1], e2.outputs[0])
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], add.outputs[0])
    return mat


# ------------------------------------------------------------ geometry nodes
def gn_tree(name, inputs):
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ids = {}
    for nm, kind, default in inputs:
        sk = tree.interface.new_socket(nm, in_out="INPUT", socket_type=kind)
        if default is not None:
            sk.default_value = default
        ids[nm] = sk.identifier
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = Graph(tree)
    return tree, g, g.node("NodeGroupInput"), g.node("NodeGroupOutput"), ids


F, I = "NodeSocketFloat", "NodeSocketInt"


def gn_annulus():
    """Annulus built from a grid: X -> angle, Y -> radius; optional ripple."""
    tree, g, gi, go, ids = gn_tree("GN_Disk_Annulus", [
        ("Inner Radius", F, 6.0), ("Outer Radius", F, 40.0), ("Time", F, 0.0),
        ("Deformation", F, 0.0), ("Height", F, 0.0), ("Angular Segments", I, 384), ("Radial Segments", I, 24),
        ("Material", "NodeSocketMaterial", None)])
    grid = g.node("GeometryNodeMeshGrid")
    grid.inputs["Size X"].default_value = grid.inputs["Size Y"].default_value = 1.0
    g.put(grid.inputs["Vertices X"], gi.outputs["Angular Segments"])
    g.put(grid.inputs["Vertices Y"], gi.outputs["Radial Segments"])
    sep = g.node("ShaderNodeSeparateXYZ")
    g.put(sep.inputs[0], g.node("GeometryNodeInputPosition").outputs[0])
    th = g.m("MULTIPLY", g.m("ADD", sep.outputs[0], 0.5), 2 * pi)
    rr = g.m("ADD", gi.outputs["Inner Radius"], g.m("MULTIPLY", g.m("ADD", sep.outputs[1], 0.5),
             g.m("SUBTRACT", gi.outputs["Outer Radius"], gi.outputs["Inner Radius"])))
    a = g.m("SUBTRACT", th, g.m("MULTIPLY", g.m("POWER", rr, -1.5), gi.outputs["Time"]))
    nz = g.node("ShaderNodeTexNoise")
    g.put(nz.inputs["Vector"], g.xyz(g.m("MULTIPLY", g.m("COSINE", a), 3.0), g.m("MULTIPLY", g.m("SINE", a), 3.0),
                                     g.m("MULTIPLY", rr, 0.25)))
    z = g.m("ADD", gi.outputs["Height"], g.m("MULTIPLY", g.m("SUBTRACT", nz.outputs[0], 0.5),
            g.m("MULTIPLY", rr, gi.outputs["Deformation"])))
    sp = g.node("GeometryNodeSetPosition")
    g.put(sp.inputs["Geometry"], grid.outputs["Mesh"])
    g.put(sp.inputs["Position"], g.xyz(g.m("MULTIPLY", rr, g.m("COSINE", th)), g.m("MULTIPLY", rr, g.m("SINE", th)), z))
    sm = g.node("GeometryNodeSetMaterial")
    g.put(sm.inputs["Geometry"], sp.outputs[0])
    g.put(sm.inputs["Material"], gi.outputs["Material"])
    g.put(go.inputs[0], sm.outputs[0])
    return tree, ids


def gn_particles():
    """Instanced plasma particles on Keplerian orbits: theta = theta0 + Omega t."""
    tree, g, gi, go, ids = gn_tree("GN_Keplerian_Particles", [
        ("Count", I, 30000), ("Inner Radius", F, 6.0), ("Outer Radius", F, 40.0), ("Time", F, 0.0),
        ("Scale Height", F, 0.02), ("Particle Size", F, 0.05), ("Seed", I, 7),
        ("Material", "NodeSocketMaterial", None)])
    pts = g.node("GeometryNodePoints")
    g.put(pts.inputs["Count"], gi.outputs["Count"])

    def rnd(offset, lo=0.0, hi=1.0):
        n = g.node("FunctionNodeRandomValue", data_type="FLOAT")
        sk = [s for s in n.inputs if s.enabled and s.name in ("Min", "Max")]
        sk[0].default_value, sk[1].default_value = lo, hi
        g.put([s for s in n.inputs if s.name == "Seed"][0], g.m("ADD", gi.outputs["Seed"], float(offset)))
        return [s for s in n.outputs if s.enabled][0]
    span = g.m("SUBTRACT", gi.outputs["Outer Radius"], gi.outputs["Inner Radius"])
    r = g.m("ADD", gi.outputs["Inner Radius"], g.m("MULTIPLY", span, g.m("POWER", rnd(0), 1.6)))
    th = g.m("ADD", g.m("MULTIPLY", rnd(1), 2 * pi), g.m("MULTIPLY", g.m("POWER", r, -1.5), gi.outputs["Time"]))
    z = g.m("MULTIPLY", g.m("MULTIPLY", rnd(2, -1, 1), rnd(3, 0, 1)), g.m("MULTIPLY", r, gi.outputs["Scale Height"]))
    sp = g.node("GeometryNodeSetPosition")
    g.put(sp.inputs["Geometry"], pts.outputs[0])
    g.put(sp.inputs["Position"], g.xyz(g.m("MULTIPLY", r, g.m("COSINE", th)), g.m("MULTIPLY", r, g.m("SINE", th)), z))
    ico = g.node("GeometryNodeMeshIcoSphere")
    g.put(ico.inputs["Radius"], gi.outputs["Particle Size"])
    sm = g.node("GeometryNodeSetMaterial")
    g.put(sm.inputs["Geometry"], ico.outputs[0])
    g.put(sm.inputs["Material"], gi.outputs["Material"])
    inst = g.node("GeometryNodeInstanceOnPoints")
    g.put(inst.inputs["Points"], sp.outputs[0])
    g.put(inst.inputs["Instance"], sm.outputs[0])
    g.put(inst.inputs["Scale"], rnd(4, 0.4, 1.3))
    g.put(go.inputs[0], inst.outputs[0])
    return tree, ids


def set_gn(mod, ids, **vals):
    for k, v in vals.items():
        getattr(mod.properties.inputs, ids[k.replace("_", " ")]).value = v


# -------------------------------------------------------------------- build
def build(cfg):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = "BLACK_HOLE_SCENE"
    root = bpy.data.collections.new("BLACK_HOLE_SCENE")
    sc.collection.children.link(root)
    for name in HIERARCHY:
        c = bpy.data.collections.new(name)
        root.children.link(c)

    hole, d, an = cfg["black_hole"], cfg["disk"], cfg["animation"]
    U = hole["blender_units_per_m"]
    if hole["spin"] != 0.0:
        raise SystemExit("The renderer is Schwarzschild only; the Kerr solver lives in physics/geodesic_solver.py.")
    bh = bp.SchwarzschildBlackHole(mass_solar=hole["mass_solar"])
    if d["r_inner"] < bh.isco:
        raise SystemExit("r_inner must be >= 6 (ISCO): circular orbits are unstable below it.")

    # Timeline.  t = seconds * time_scale depends on time, not on frame count.
    fps = sc.render.fps = an["fps"]
    sc.frame_start, sc.frame_end = 1, round(an["duration_seconds"] * fps)
    ctrl = empty("BH_Controller", "BLACK_HOLE_CORE", 3 * U, "CUBE",
                 time_scale=cfg["time"]["time_scale_m_per_second"], mass_solar=hole["mass_solar"])
    ctrl.id_properties_ui("time_scale").update(description="Simulated time (units of m = GM/c^3) per second of film")

    def drive_time(owner, path="default_value"):
        drive(owner, path, "(frame - 1) / fps * ts", fps=(sc, "render.fps"), ts=(ctrl, '["time_scale"]'))

    # --- core
    eh = sphere("Event_Horizon", "BLACK_HOLE_CORE", bh.horizon * U)
    eh.data.materials.append(horizon_material())
    for name, rad in (("Photon_Sphere_Guide", bh.photon_sphere), ("Shadow_Reference", bh.critical_impact)):
        circle(name, "BLACK_HOLE_CORE", rad * U).hide_render = True

    # --- effects: properties here drive the shader
    lens = sphere("Gravitational_Lensing", "RELATIVISTIC_EFFECTS", 600 * U, 32, 16)
    lens.display_type = "BOUNDS"
    for a in ("diffuse", "glossy", "transmission", "volume_scatter", "shadow"):
        setattr(lens, "visible_" + a, False)
    dop = empty("Doppler_Emission", "RELATIVISTIC_EFFECTS", strength=cfg["effects"]["doppler"])
    red = empty("Gravitational_Redshift", "RELATIVISTIC_EFFECTS", strength=cfg["effects"]["gravitational_redshift"])
    ring = empty("Photon_Ring", "RELATIVISTIC_EFFECTS", max_disk_crossings=cfg["solver"]["max_disk_crossings"])
    stars = empty("Starfield", "SPACE_ENVIRONMENT", intensity=cfg["effects"]["star_intensity"])
    neb = empty("Nebula", "SPACE_ENVIRONMENT", intensity=cfg["effects"]["nebula_intensity"])
    gain = empty("Disk_Emission", "LIGHTING_SYSTEM", gain=d["emission_gain"])
    glow = empty("Atmospheric_Glow", "LIGHTING_SYSTEM", strength=cfg["render"]["glare_strength"])

    # --- camera: keyed spherical coordinates, everything else derived
    cam = new_object("Main_Camera", bpy.data.cameras.new("Main_Camera"), "CAMERA_SYSTEM")
    tgt = empty("Camera_Target", "CAMERA_SYSTEM", 2 * U)
    cam.data.sensor_width = 36.0
    cam.data.clip_start, cam.data.clip_end = 0.05 * U, 3000 * U
    keys = ("distance", "elevation_deg", "azimuth_deg", "roll_deg")
    for k in an["camera_keys"]:
        fr = 1 + k["time"] * fps
        for p in keys:
            cam[p] = float(k[p])
            cam.keyframe_insert(f'["{p}"]', frame=min(fr, sc.frame_end))
        cam.data.lens = k["lens_mm"]
        cam.data.keyframe_insert("lens", frame=min(fr, sc.frame_end))
    for idb in (cam, cam.data):
        for layer in idb.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        fc.auto_smoothing = "CONT_ACCEL"
                        for kp in fc.keyframe_points:
                            kp.interpolation = "BEZIER"
                            kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"
                        fc.update()
    V = dict(r=(cam, '["distance"]'), e=(cam, '["elevation_deg"]'), a=(cam, '["azimuth_deg"]'))
    for i, ex in enumerate(("r*cos(radians(e))*cos(radians(a))", "r*cos(radians(e))*sin(radians(a))", "r*sin(radians(e))")):
        drive(cam, "location", f"{U}*{ex}", i, **V)
    # The target sits on the hole; tilting it rolls the camera about its axis.
    drive(tgt, "rotation_euler", "radians(x)", 0, x=(cam, '["roll_deg"]'))
    drive(tgt, "rotation_euler", "radians(a)", 2, a=(cam, '["azimuth_deg"]'))
    con = cam.constraints.new("TRACK_TO")
    con.target, con.track_axis, con.up_axis, con.use_target_z = tgt, "TRACK_NEGATIVE_Z", "UP_Y", True
    sc.camera = cam

    # --- scientific shader
    sc.render.engine = "CYCLES"
    sc.cycles.shading_system = True
    mat, osl = lens_material(cfg, U)
    lens.data.materials.append(mat)
    for i, ax in enumerate("XYZ"):
        drive(osl.inputs["Cam" + ax], "default_value", "v", v=(cam, "LOC_" + ax))
    drive_time(osl.inputs["Time"])
    for sock, ob, prop in (("Doppler", dop, "strength"), ("Redshift", red, "strength"),
                           ("MaxCrossings", ring, "max_disk_crossings"), ("Stars", stars, "intensity"),
                           ("Nebula", neb, "intensity"), ("Gain", gain, "gain")):
        drive(osl.inputs[sock], "default_value", "v", v=(ob, f'["{prop}"]'))

    # --- preview geometry
    group = flat_disk_group(cfg, ctrl)
    mats = {n: flat_disk_material(n, group, nz, al, drive_time) for n, nz, al in
            (("M_Hot_Plasma", 0.5, 1.0), ("M_Accretion_Disk", 0.8, 0.95), ("M_Outer_Disk", 1.1, 0.85), ("M_Plasma_Layer", 1.8, 0.35))}
    ann, aid = gn_annulus()
    ri, ro = d["r_inner"], d["r_outer"]
    r1, r2 = ri * 2, ri + (ro - ri) * 0.5
    for name, a, b, m, defo, hgt in (
            ("Inner_Disk", ri, r1, "M_Hot_Plasma", 0, 0), ("Middle_Disk", r1, r2, "M_Accretion_Disk", 0, 0),
            ("Outer_Disk", r2, ro, "M_Outer_Disk", 0, 0), ("Plasma_Layers", ri * 1.05, ro * .9, "M_Plasma_Layer", .035, .35)):
        ob = new_object(name, bpy.data.meshes.new(name), "ACCRETION_DISK")
        ob.scale = (U,) * 3
        mod = ob.modifiers.new("Annulus", "NODES")
        mod.node_group = ann
        set_gn(mod, aid, Inner_Radius=float(a), Outer_Radius=float(b), Deformation=float(defo), Height=float(hgt),
               Material=mats[m], Radial_Segments=64 if defo else 24, Angular_Segments=384)
        drive_time(getattr(mod.properties.inputs, aid["Time"]), "value")
    vol = sphere("Turbulence", "ACCRETION_DISK", 1.0, 64, 16)
    vol.scale = (ro * U, ro * U, 0.12 * ro * U)
    vol.data.materials.append(atmosphere_material(cfg))
    vol.display_type = "WIRE"
    ptree, pid = gn_particles()
    ps = new_object("Particle_System", bpy.data.meshes.new("Particle_System"), "ACCRETION_DISK")
    ps.scale = (U,) * 3
    mod = ps.modifiers.new("Keplerian_Particles", "NODES")
    mod.node_group = ptree
    set_gn(mod, pid, Count=30000, Inner_Radius=float(ri), Outer_Radius=float(ro), Seed=d["seed"], Material=mats["M_Hot_Plasma"])
    drive_time(getattr(mod.properties.inputs, pid["Time"]), "value")
    bg = sphere("Background", "SPACE_ENVIRONMENT", 900 * U, 64, 32)
    bg.data.materials.append(starfield_material(stars, neb))
    bg.display_type = "BOUNDS"

    # --- view layers
    sc.view_layers[0].name = "SCIENTIFIC"
    pv = sc.view_layers.new("PREVIEW")
    for vl, hidden in ((sc.view_layers["SCIENTIFIC"], FLAT_ONLY), (pv, ("RELATIVISTIC_EFFECTS",))):
        for lc in vl.layer_collection.children[root.name].children:
            lc.exclude = lc.name in hidden

    # --- world and render settings
    w = bpy.data.worlds.new("Space")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
    rc = cfg["render"]
    cy = sc.cycles
    cy.samples, cy.preview_samples = rc["final_samples"], 16
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold, cy.adaptive_min_samples = 0.008, 32
    # The scientific shader has no Monte Carlo noise, only edge aliasing;
    # a denoiser would erase stars and disk filaments.
    cy.use_denoising = False
    cy.sample_clamp_direct = cy.sample_clamp_indirect = 0.0
    cy.max_bounces, cy.transparent_max_bounces, cy.volume_bounces = 2, 16, 0
    cy.pixel_filter_type, cy.filter_width = "BLACKMAN_HARRIS", 1.5
    cy.seed = d["seed"]
    r = sc.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = rc["width"], rc["height"], 100
    r.use_motion_blur = False
    r.use_persistent_data = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode, r.image_settings.color_depth = "RGB", "8"
    r.filepath = "//../output/frames/frame_"
    comp.setup_colour(sc, rc)
    glare = comp.setup_compositor(sc, rc)
    drive(glare.inputs["Strength"], "default_value", "v", v=(glow, '["strength"]'))
    comp.set_mode(sc, "SCIENTIFIC")
    sc.frame_set(sc.frame_end)
    return sc


if __name__ == "__main__":
    scene = build(bp.load_config())
    out = ROOT / "blender" / "black_hole_scene.blend"
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
    print("saved", out)
    bh_ = bp.SchwarzschildBlackHole(mass_solar=scene.objects["BH_Controller"]["mass_solar"])
    ts = scene.objects["BH_Controller"]["time_scale"]
    print(f"1 m = {bh_.length_unit_m/1e3:.3e} km; 1 s of film = {ts*bh_.time_unit_s/3600:.2f} h; "
          f"ISCO period = {bh_.orbital_period(6)/ts:.1f} s of film")
