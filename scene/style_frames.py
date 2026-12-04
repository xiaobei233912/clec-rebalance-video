"""Render the photographed elements of the five approved-stage style frames.

blender -b --python-exit-code 1 --python scene/style_frames.py
Optional panel selector, e.g. -- 03 04b. Blender 5.3, Cycles/OptiX.
No lettering is baked into the 3D plates.
"""
import json
import math
import runpy
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "work" / "plates"
DATA = json.loads((ROOT / "timeline.json").read_text(encoding="utf-8-sig"))
if DATA != runpy.run_path(str(ROOT / "numbers.py"))["timeline"]():
    raise ValueError("timeline.json differs from the verified numbers.py output")
PALETTE = {"QQQ": "6FA8FF", "QLD": "F2B544", "cash": "CFE8E0", "profit": "FFD27A",
           "ink": "07080B", "ground": "0E1117", "paper": "EDEFF3", "mute": "8A93A3", "stop": "FF6B6B"}
BOTTOM, DATUM, RIM, RAD, SCALE = .12, .34, 3.22, .77, .0213
PI2 = 2 * math.pi
Z = Vector((0, 0, 1))


def color(key, power=1):
    raw = PALETTE.get(key, key)
    srgb = [int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(power * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
                 for v in srgb)


def solid(name, key, rough=.2, metal=0, transmit=0, ior=1.45,
          emission=0, scatter=0, multiplier=1, coat=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    col = color(key, multiplier) + (1,)
    for socket, value in {
        "Base Color": col, "Roughness": rough, "Metallic": metal,
        "Transmission Weight": transmit, "IOR": ior, "Emission Color": col,
        "Emission Strength": emission, "Subsurface Weight": scatter,
        "Subsurface Radius": (.65, .65, .65), "Subsurface Scale": .12,
        "Coat Weight": coat, "Coat Roughness": .12,
    }.items():
        shader.inputs[socket].default_value = value
    return mat


def glass(name, rough, ior, tint="paper"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    optic = nodes.get("Principled BSDF")
    optic.inputs["Transmission Weight"].default_value = 1
    optic.inputs["Transmission Dispersion Scale"].default_value = .018
    optic.inputs["Transmission Dispersion Abbe Number"].default_value = 64
    optic.inputs["IOR"].default_value = ior
    optic.inputs["Roughness"].default_value = rough
    optic.inputs["Base Color"].default_value = tuple(.975 + .025 * c for c in color(tint)) + (1,)
    neutral = nodes.new("ShaderNodeBsdfGlass")
    neutral.inputs["IOR"].default_value = ior
    neutral.inputs["Roughness"].default_value = rough
    neutral.inputs["Color"].default_value = optic.inputs["Base Color"].default_value
    dielectric = nodes.new("ShaderNodeMixShader")
    dielectric.inputs[0].default_value = .01
    links.new(neutral.outputs[0], dielectric.inputs[1])
    links.new(optic.outputs[0], dielectric.inputs[2])
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    ray = nodes.new("ShaderNodeLightPath")
    switch = nodes.new("ShaderNodeMixShader")
    links.new(ray.outputs["Is Shadow Ray"], switch.inputs[0])
    links.new(dielectric.outputs[0], switch.inputs[1])
    links.new(transparent.outputs[0], switch.inputs[2])
    links.new(switch.outputs[0], nodes.get("Material Output").inputs["Surface"])
    return mat


def objmesh(name, verts, faces, mat):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def turn(name, center, profile, mat, ripple=0, segments=160):
    """Closed turned body, with optional radial/azimuthal ripple at the free surface."""
    verts, faces = [], []
    for ring, (radius, height, *wave) in enumerate(profile):
        for j in range(segments):
            a = PI2 * j / segments
            dz = 0
            if wave:
                d = math.hypot(radius * math.cos(a) - .1, radius * math.sin(a) + .06)
                dz = ripple * math.cos(23 * d) * math.exp(-2.5 * d) * wave[0]
            verts.append((center[0] + radius * math.cos(a), center[1] + radius * math.sin(a), height + dz))
            if ring:
                q, q1 = ring * segments + j, ring * segments + (j + 1) % segments
                faces.append((q - segments, q1 - segments, q1, q))
    return objmesh(name, verts, faces, mat)


def liquid(name, x, y, bottom, top, mat, ripple=.012):
    radius = RAD - .071
    profile = [(.0001, bottom), (radius - .028, bottom), (radius, bottom + .016),
               (radius, top + .008), (radius - .009, top + .012), (radius - .027, top)]
    profile.extend((max(.0001, (radius - .039) * (1 - i / 40)), top, 1) for i in range(41))
    return turn(name, (x, y), profile, mat, ripple=ripple)


def cord(name, points, radius, mat):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution = radius, 5
    data.resolution_u = 24
    spline = data.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for point, xyz in zip(spline.points, points):
        point.co = (*xyz, 1)
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def ring(name, x, y, z, r, thickness, mat):
    pts = [(x + r * math.cos(PI2 * k / 192), y + r * math.sin(PI2 * k / 192), z) for k in range(193)]
    return cord(name, pts, thickness, mat)


def axial(name, a, b, radius, material, bevel=.008):
    a, b = Vector(a), Vector(b)
    axis = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=axis.length, location=(a + b) / 2)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = axis.to_track_quat("Z", "Y").to_euler()
    obj.data.materials.append(material)
    beveler = obj.modifiers.new("Rolled edges", "BEVEL")
    beveler.width, beveler.segments = bevel, 3
    for face in obj.data.polygons:
        face.use_smooth = len(face.vertices) == 4
    return obj


def ingredients():
    return {
        "glass": glass("Optical borosilicate • 4 mm effective wall", .042, 1.465),
        "tube": glass("Clear transfer line", .055, 1.375),
        "silver": solid("Satin titanium", "mute", .26, .82),
        "black": solid("DLC gasket", "ground", .26, .66),
        "etch": solid("Silk etching", "mute", .44, .2, multiplier=.62),
        "h": solid("Cash reference • satin mint", "cash", .26, .34, emission=.35),
        "stop": solid("Locked shutter indicator", "stop", .22, .25, emission=.45),
        "stream": solid("Continuous blue transfer", "QQQ", .15, .08, transmit=.22, emission=.6, scatter=.06, coat=.4),
        "capsule": solid("D • minted fixed dose", "cash", .14, .08, transmit=.25, emission=.6, scatter=.07, coat=.4),
        "surplus": solid("Overweight tranche", "QQQ", .14, .03, transmit=.25, emission=.7, scatter=.08, coat=.25),
    }


def fluid_shader(name, key, density, emission, multiplier=1):
    material = solid(name, key, .095, .015, .74, 1.333, emission, .045, multiplier, .22)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    absorption = nodes.new("ShaderNodeVolumeAbsorption")
    absorption.inputs["Color"].default_value = color(key) + (1,)
    absorption.inputs["Density"].default_value = density
    links.new(absorption.outputs["Volume"], nodes.get("Material Output").inputs["Volume"])
    return material


def tank(asset, x, y, panel, frame, m):
    amount = panel["balances"][asset]
    height = DATUM + amount * SCALE
    dim = .7 if frame == "03" and asset == "QQQ" else 1
    liquor = fluid_shader(asset + " • body", asset, .8 if asset != "cash" else 1.0, .10, dim)
    body = [(.0001, BOTTOM + .03), (.65, BOTTOM + .03), (.718, BOTTOM + .052),
            (.753, BOTTOM + .10), (RAD, BOTTOM + .18), (RAD, RIM - .047),
            (RAD - .006, RIM - .02), (RAD - .020, RIM - .004), (RAD - .034, RIM),
            (RAD - .050, RIM - .007), (RAD - .059, RIM - .022),
            (RAD - .061, RIM - .043), (RAD - .061, DATUM + .064),
            (RAD - .077, DATUM + .021), (RAD - .119, DATUM - .006), (.0001, DATUM - .006)]
    turn(asset + " | hollow glass", (x, y), body, m["glass"])
    # Two precise circumferential seams on a beveled, floating metal heel.
    heel = [(.0001, BOTTOM - .011), (.645, BOTTOM - .011), (.678, BOTTOM),
            (.704, BOTTOM + .018), (.705, BOTTOM + .046), (.684, BOTTOM + .063), (.0001, BOTTOM + .063)]
    turn(asset + " | foot", (x, y), heel, m["black"])
    ring(asset + " | heel polish", x, y, BOTTOM + .025, .705, .009, m["silver"])
    ring(asset + " | undercut", x, y, BOTTOM + .060, .701, .005, m["silver"])

    principal = panel.get("qld_principal")
    split_profit = asset == "QLD" and (panel.get("qld_profit") or 0) > 0 and principal is not None
    split_excess = frame == "02" and asset == "QQQ"
    if split_profit or split_excess:
        split = DATUM + (principal if split_profit else panel["after"][asset]) * SCALE
        liquid(asset + " | body", x, y, DATUM, split, liquor, 0)
        top = (fluid_shader(asset + " | profit", "profit", .40, .17)
               if split_profit else m["surplus"])
        liquid(asset + " | separate tranche", x, y, split + .001, height, top, .013)
    else:
        liquid(asset + " | liquid", x, y, DATUM, height, liquor)

    # Short satin etched graduations restricted to one meridian of the wall.
    for i in range(1, 14):
        z = DATUM + SCALE * i * 10
        start = -1.08
        span = .21 if i % 5 == 0 else .09
        arc = [(x + (RAD + .001) * math.cos(start + span * j / 8),
                y + (RAD + .001) * math.sin(start + span * j / 8), z) for j in range(9)]
        cord("Glass graduation", arc, .0045, m["etch"])
    if asset == "cash" and frame in {"04", "05"} and "QLD" in panel["balances"]:
        ring("H | reference ring", x, y, DATUM + SCALE * panel["h"], RAD + .012, .012, m["h"])
    if frame == "02":
        ring(asset + " | target", x, y, DATUM + panel["after"][asset] * SCALE, RAD + .009, .009, m["etch"])


def dim_qqq(scene):
    layer = bpy.context.view_layer
    layer.use_pass_object_index = True
    tree = bpy.data.node_groups.new("Product isolate • QQQ 70%", "CompositorNodeTree")
    scene.compositing_node_group = tree
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    render = tree.nodes.new("CompositorNodeRLayers")
    mask = tree.nodes.new("CompositorNodeIDMask")
    mask.inputs["Index"].default_value = 1
    mask.inputs["Anti-Alias"].default_value = True
    tree.links.new(render.outputs["Object Index"], mask.inputs[0])
    multiply = tree.nodes.new("ShaderNodeMix")
    multiply.data_type = "RGBA"
    multiply.blend_type = "MULTIPLY"
    tree.links.new(mask.outputs[0], next(s for s in multiply.inputs if s.name == "Factor" and s.enabled))
    tree.links.new(render.outputs["Image"], next(s for s in multiply.inputs if s.name == "A" and s.enabled))
    next(s for s in multiply.inputs if s.name == "B" and s.enabled).default_value = (.7, .7, .7, 1)
    out = tree.nodes.new("NodeGroupOutput")
    tree.links.new(next(s for s in multiply.outputs if s.enabled), out.inputs[0])


def pipe(panel, positions, frame, m):
    transfer = panel["transfer"]
    src, dest = transfer["source"], transfer["destination"]
    x1, y1 = positions[src]
    x2, y2 = positions[dest]
    sign = 1 if x2 > x1 else -1
    start_z = DATUM + SCALE * panel["balances"][src] - .06
    end_z = DATUM + SCALE * panel["balances"][dest] - .08
    start = Vector((x1 + sign * .685, y1 - .33, start_z))
    end = Vector((x2 - sign * .685, y2 - .33, end_z))

    def path(t):
        q = t * t * (3 - 2 * t)
        return Vector((start.x + (end.x - start.x) * t,
                       start.y + (end.y - start.y) * t - .045 * math.sin(math.pi * t) ** 2,
                       start.z + (end.z - start.z) * q))

    radius = .105 if frame == "02" else .142
    # Optical shell with real exterior, interior and a bore. No duplicate-volume glass.
    pts = [path(i / 120) for i in range(121)]
    verts, faces = [], []
    res = 48
    for j, (point, r) in enumerate([(p, radius) for p in pts] + [(p, radius - .014) for p in reversed(pts)]):
        index = j if j <= 120 else 241 - j
        tangent = (pts[min(120, index + 1)] - pts[max(0, index - 1)]).normalized()
        u = tangent.cross(Z).normalized()
        v = tangent.cross(u).normalized()
        for k in range(res):
            a = PI2 * k / res
            verts.append(tuple(point + r * (u * math.cos(a) + v * math.sin(a))))
            jj = (j + 1) % 242
            faces.append((j * res + k, j * res + (k + 1) % res, jj * res + (k + 1) % res, jj * res + k))
    objmesh("Clear formed transfer pipe", verts, faces, m["tube"])
    for endpoint, direction in [(start, sign), (end, -sign)]:
        axis = Vector((direction, 0, 0))
        axial("Ferrule · brushed collar", endpoint - .04 * axis, endpoint + .052 * axis, radius * 1.32, m["silver"])
        axial("Ferrule · gasket", endpoint + .055 * axis, endpoint + .073 * axis, radius * 1.18, m["black"])
    t = float(transfer["progress"])
    if frame == "02":
        cord("Unbroken fluid column", pts, radius * .57, m["stream"])
        return path(t)
    # One constant capsule mesh for all D shots. It advances without changing size.
    # Mild afterglow is the fluid inside the seal; only the glass line has hard ends.
    p = path(max(.22, min(t, .77)))
    tangent = (path(min(1, max(.22, min(t, .77)) + .015)) - p).normalized()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=p)
    marker = bpy.context.object
    marker.name = "D | fixed-dose fluid marker"
    marker.scale = (.083, .083, .205)
    marker.rotation_euler = tangent.to_track_quat("Z", "Y").to_euler()
    marker.data.materials.append(m["capsule"])
    for face in marker.data.polygons:
        face.use_smooth = True
    return p


def valve(pos, panel, m):
    x, y = pos
    z = DATUM + panel["balances"]["cash"] * SCALE - .09
    p = Vector((x - .63, y - .43, z))
    axis = Vector((-.68, -.73, 0))
    axial("Shutoff body", p, p + .13 * axis, .18, m["silver"])
    axial("Sealed valve face", p + .13 * axis, p + .146 * axis, .151, m["black"])
    axial("Shutoff stem", p + .146 * axis, p + .183 * axis, .066, m["silver"])
    q = p + .196 * axis
    lateral = Vector((axis.y, -axis.x, 0))
    pts = [tuple(q + .183 * (math.cos(i * PI2 / 96) * lateral + math.sin(i * PI2 / 96) * Z)) for i in range(97)]
    cord("Closed wheel", pts, .023, m["stop"])
    for i in range(3):
        angle = i * PI2 / 3
        cord("Valve wheel spoke", [q, q + .175 * (math.cos(angle) * lateral + math.sin(angle) * Z)], .015, m["stop"])
    return q


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def softbox(name, origin, target, width, height, power, key):
    light = bpy.data.lights.new(name, "AREA")
    light.shape, light.size, light.size_y = "RECTANGLE", width, height
    light.energy, light.color = power, color(key)
    obj = bpy.data.objects.new(name, light)
    bpy.context.collection.objects.link(obj)
    obj.location = origin
    aim(obj, target)


def setup_camera(name, scene, w, h):
    frame = name[:2]
    lens, azimuth, angle, width = {
        "01": (82, 7, 13, 8.32), "02": (95, 4, 10, 7.0), "03": (88, 4, 12, 8.38),
        "04": (90, 3, 11, 13.4), "05": (76, 10, 36, 7.7)
    }[frame]
    distance = width * lens / 36
    az, pitch = math.radians(azimuth), math.radians(angle)
    target = Vector((.21 if frame in {"01", "02", "03"} else 0, 0, 1.48))
    view = Vector((math.sin(az) * math.cos(pitch), -math.cos(az) * math.cos(pitch), math.sin(pitch)))
    cam = bpy.data.cameras.new("Product lens")
    cam.lens, cam.sensor_width, cam.sensor_fit = lens, 36, "HORIZONTAL"
    obj = bpy.data.objects.new("Camera", cam)
    bpy.context.collection.objects.link(obj)
    obj.location = target + distance * view
    aim(obj, target)
    cam.dof.use_dof = True
    cam.dof.focus_distance = distance - .28
    cam.dof.aperture_fstop = 4 if frame != "05" else 5.6
    cam.dof.aperture_blades = 9
    scene.camera = obj
    scene.render.resolution_x, scene.render.resolution_y = w, h
    bpy.context.view_layer.update()
    return obj, {"focal_mm": lens, "azimuth_deg": azimuth, "elevation_deg": angle, "f_stop": cam.dof.aperture_fstop}


def render(name, panel, samples, percent):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    pref = bpy.context.preferences.addons["cycles"].preferences
    pref.compute_device_type = "OPTIX"
    pref.get_devices()
    for device in pref.devices:
        device.use = device.type == "OPTIX"
    if not any(d.type == "OPTIX" and d.use for d in pref.devices):
        raise RuntimeError("OptiX device unavailable")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = .014
    scene.cycles.adaptive_min_samples = min(40, samples)
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPTIX"
    scene.cycles.max_bounces = 20
    scene.cycles.transmission_bounces = 16
    scene.cycles.glossy_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.sample_clamp_indirect = 4
    scene.world = bpy.data.worlds.new("Studio • midnight")
    scene.world.use_nodes = True
    world = scene.world.node_tree.nodes.get("Background")
    world.inputs["Color"].default_value = color("mute") + (1,)
    world.inputs["Strength"].default_value = .14
    scene.view_settings.view_transform = "AgX"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.resolution_percentage = percent
    frame = name[:2]
    w, h = (1000, 340) if frame == "04" else (440, 320) if frame == "05" else (1080, 750)
    cam, optics = setup_camera(name, scene, w, h)
    m = ingredients()
    # Very dark plane picks up broad, low-intensity reflections only.
    floor = solid("Smoked graphite stage", "ink", .30, .15)
    floor.node_tree.nodes.get("Principled BSDF").inputs["Specular IOR Level"].default_value = .19
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, 0))
    bpy.context.object.name = "Studio cyclorama floor"
    bpy.context.object.data.materials.append(floor)
    softbox("Key | broad camera left", (-4.6, -4.5, 7), (-.3, 0, 1.0), 3.2, 5, 510, "paper")
    softbox("Edge | cool right strip", (4.4, 1.2, 4.6), (0, 0, 1.4), .72, 5.4, 610, "cash")
    softbox("Vertical strip left", (-5, .2, 3.5), (0, 0, 1.55), .46, 5.8, 340, "paper")
    softbox("Overhead silk", (1.5, 3.9, 7.7), (0, 0, 1), 6.2, 3, 530, "paper")
    softbox("Camera fill", (1.5, -7, 4.5), (0, 0, 1.8), 4.6, 2.8, 75, "paper")
    if "QLD" in panel["balances"]:
        positions = {"QQQ": (-2.22, .10), "QLD": (0, -.12), "cash": (2.22, .10)}
    else:
        positions = {"QQQ": (-1.55, 0), "cash": (1.55, 0)}
    for asset, (x, y) in positions.items():
        objects_before = set(scene.objects)
        tank(asset, x, y, panel, frame, m)
        if frame == "03" and asset == "QQQ":
            for obj in set(scene.objects) - objects_before:
                obj.pass_index = 1
            dim_qqq(scene)
    def project(co):
        v = world_to_camera_view(scene, cam, Vector(co))
        return [round(v.x * w, 1), round((1 - v.y) * h, 1)]
    anchors = {"size": [w, h], "optics": optics, "vessels": {}}
    for asset, (x, y) in positions.items():
        point = lambda z: project((x, y - RAD, z))
        info = {"rim": point(RIM), "base": point(BOTTOM), "level": point(DATUM + panel["balances"][asset] * SCALE)}
        if asset == "cash" and frame in {"04", "05"} and "QLD" in positions:
            info["h"] = project((x + RAD, y, DATUM + panel["h"] * SCALE))
        if frame == "02":
            info["target"] = project((x - RAD if asset == "QQQ" else x + RAD, y, DATUM + panel["after"][asset] * SCALE))
        anchors["vessels"][asset] = info
    if frame in {"02", "03", "04"}:
        anchors["capsule"] = project(pipe(panel, positions, frame, m))
    if name == "04b":
        anchors["valve"] = project(valve(positions["cash"], panel, m))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / (name + ".json")).write_text(json.dumps(anchors, indent=2), encoding="utf-8")
    target = OUTPUT / (name + ".png" if percent == 100 else name + "-proof.png")
    scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)


panels = {}
for frame, entry in DATA["style_frames"].items():
    for index, panel in enumerate(entry["panels"]):
        panels[frame + (chr(97 + index) if len(entry["panels"]) > 1 else "")] = panel
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
proof = "--proof" in args
selected = [arg for arg in args if arg != "--proof"] or list(panels)
for selected_id in selected:
    render(selected_id, panels[selected_id], 24 if proof else 160, 60 if proof else 100)
anchors = {key: json.loads((OUTPUT / (key + ".json")).read_text(encoding="utf-8")) for key in panels if (OUTPUT / (key + ".json")).exists()}
(OUTPUT / "anchors.json").write_text(json.dumps(anchors, indent=2), encoding="utf-8")
