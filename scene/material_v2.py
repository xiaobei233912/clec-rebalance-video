"""Stage-two optical cylinders. Geometry uses one world-space height scale in every shot."""
from math import cos, exp, pi, sin, radians

import bpy
from mathutils import Vector


BOTTOM, DATUM, RIM, RAD, SCALE = .085, .45, 3.465, .65, .0225
WALL = .024
WET_RADIUS = RAD - WALL - .003
TAU = 2 * pi
PALETTE = {
    "QQQ": "6FA8FF", "QLD": "F2B544", "cash": "CFE8E0", "profit": "FFD27A",
    "paper": "EDEFF3", "mute": "8A93A3", "ground": "0E1117",
}


def rgb(key):
    value = PALETTE[key]
    channels = [int(value[k:k+2], 16) / 255 for k in (0, 2, 4)]
    return tuple(c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
                 for c in channels) + (1,)


def material(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.remove(nodes.get("Principled BSDF"))
    return mat, nodes, mat.node_tree.links, nodes.get("Material Output")


def enamel(name, key, strength, metal=.3):
    mat, n, l, out = material(name)
    p = n.new("ShaderNodeBsdfPrincipled")
    for pin, v in {"Base Color": rgb(key), "Metallic": metal, "Roughness": .26,
                   "Emission Color": rgb(key), "Emission Strength": strength}.items():
        p.inputs[pin].default_value = v
    l.new(p.outputs[0], out.inputs["Surface"])
    return mat


def wall_optics(name, interior=False):
    """Coated parallel sleeve; straight transmission suppresses reflected ghost images.

    The outer face retains the angular Fresnel reflection from the strip lights.
    The inner face is anti-reflective. The solid foot is a separate refractive body.
    """
    mat, n, l, out = material(name)
    clear = n.new("ShaderNodeBsdfTransparent")
    if interior:
        l.new(clear.outputs[0],out.inputs["Surface"])
        return mat
    # Analytic softbox reflections in the object's 3-D normal field keep the
    # optical coating clear of a second reflection of the liquid. The rolloff
    # is continuous and the actual shell has no luminous edge geometry.
    geo = n.new("ShaderNodeNewGeometry")
    def strip(normal, exponent, power):
        dot = n.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = normal
        l.new(geo.outputs["Normal"],dot.inputs[0])
        positive = n.new("ShaderNodeMath")
        positive.operation = "MAXIMUM"
        positive.inputs[1].default_value = 0
        l.new(dot.outputs["Value"],positive.inputs[0])
        curve = n.new("ShaderNodeMath")
        curve.operation = "POWER"
        curve.inputs[1].default_value = exponent
        l.new(positive.outputs[0],curve.inputs[0])
        boost = n.new("ShaderNodeMath")
        boost.operation = "MULTIPLY"
        boost.inputs[1].default_value = power
        l.new(curve.outputs[0],boost.inputs[0])
        return boost.outputs[0]
    left = strip((-.875,-.484,0),220,.37)
    right = strip((.967,-.255,0),280,.55)
    both = n.new("ShaderNodeMath")
    both.operation = "ADD"
    l.new(left,both.inputs[0])
    l.new(right,both.inputs[1])
    fresnel = n.new("ShaderNodeFresnel")
    fresnel.inputs["IOR"].default_value = 1.43
    scale = n.new("ShaderNodeMath")
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = .23
    l.new(fresnel.outputs[0], scale.inputs[0])
    band = n.new("ShaderNodeMath")
    band.operation = "ADD"
    l.new(both.outputs[0],band.inputs[0])
    l.new(scale.outputs[0],band.inputs[1])
    tint = n.new("ShaderNodeEmission")
    tint.inputs["Color"].default_value = rgb("paper")
    l.new(band.outputs[0],tint.inputs["Strength"])
    mix = n.new("ShaderNodeAddShader")
    l.new(clear.outputs[0],mix.inputs[0])
    l.new(tint.outputs[0],mix.inputs[1])
    # The far wall faces away from the viewer. Its grazing reflection would
    # contain a virtual image of the contact line, projected into the air column.
    no_return = n.new("ShaderNodeMixShader")
    l.new(geo.outputs["Backfacing"], no_return.inputs[0])
    l.new(mix.outputs[0], no_return.inputs[1])
    l.new(clear.outputs[0], no_return.inputs[2])
    l.new(no_return.outputs[0], out.inputs["Surface"])
    return mat


def base_optics():
    mat, n, l, out = material("Fused silica • ground and polished foot")
    glass = n.new("ShaderNodeBsdfGlass")
    glass.inputs["Color"].default_value = (.985,.993,.995,1)
    glass.inputs["IOR"].default_value = 1.465
    glass.inputs["Roughness"].default_value = .039
    clear = n.new("ShaderNodeBsdfTransparent")
    path = n.new("ShaderNodeLightPath")
    mix = n.new("ShaderNodeMixShader")
    l.new(path.outputs["Is Shadow Ray"], mix.inputs[0])
    l.new(glass.outputs[0], mix.inputs[1])
    l.new(clear.outputs[0], mix.inputs[2])
    l.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def medium(key, bright=False):
    """Neutral transmissive boundary around a true emissive/absorbing volume."""
    mat, n, l, out = material("Resin • " + key + (" • bright" if bright else ""))
    clear = n.new("ShaderNodeBsdfTransparent")
    fresnel = n.new("ShaderNodeFresnel")
    fresnel.inputs["IOR"].default_value = 1.25
    limit = n.new("ShaderNodeMath")
    limit.operation = "MULTIPLY"
    limit.inputs[1].default_value = .045
    l.new(fresnel.outputs[0], limit.inputs[0])
    edge = n.new("ShaderNodeEmission")
    edge.inputs["Color"].default_value = rgb(key)
    l.new(limit.outputs[0],edge.inputs["Strength"])
    mix = n.new("ShaderNodeAddShader")
    l.new(clear.outputs[0], mix.inputs[0])
    l.new(edge.outputs[0], mix.inputs[1])
    l.new(mix.outputs[0], out.inputs["Surface"])
    absorp = n.new("ShaderNodeVolumeAbsorption")
    absorp.inputs["Color"].default_value = rgb(key)
    absorp.inputs["Density"].default_value = {"cash":.20, "QLD":1.05, "QQQ":.8, "profit":.35}[key]
    glow = n.new("ShaderNodeVolumePrincipled")
    glow.inputs["Density"].default_value = 0.0
    glow.inputs["Emission Color"].default_value = rgb(key)
    # Interior light is strongest at the lower edge and left rear. Keeping the
    # middle quieter preserves the faint reverse scale as the real optical cue.
    coords = n.new("ShaderNodeTexCoord")
    dist = n.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    dist.inputs[1].default_value = (.14,.61,.12)
    l.new(coords.outputs["Generated"],dist.inputs[0])
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].color = (1,1,1,1)
    ramp.color_ramp.elements[1].color = (.15,.15,.15,1)
    l.new(dist.outputs["Value"],ramp.inputs[0])
    amp = n.new("ShaderNodeMath")
    amp.operation = "MULTIPLY"
    amp.inputs[1].default_value = {"cash":.36, "QLD":.67, "QQQ":.75, "profit":1.0}[key] * (2.7 if bright else 1)
    l.new(ramp.outputs[0],amp.inputs[0])
    l.new(amp.outputs[0],glow.inputs["Emission Strength"])
    add = n.new("ShaderNodeAddShader")
    l.new(absorp.outputs[0], add.inputs[0])
    l.new(glow.outputs[0], add.inputs[1])
    l.new(add.outputs[0], out.inputs["Volume"])
    return mat


def lathe(name, x, y, profile, mats, bands=None):
    steps, verts, faces = 144, [], []
    closed_section = profile[0] == profile[-1]
    rings = profile[:-1] if closed_section else profile
    for radius, z in rings:
        verts.extend((x + radius*cos(TAU*j/steps), y + radius*sin(TAU*j/steps), z)
                     for j in range(steps))
    for i in range(len(profile)-1):
        for j in range(steps):
            a = i*steps+j
            b = i*steps+(j+1)%steps
            faces.append((a,b,(b+steps)%len(verts),(a+steps)%len(verts)))
    side_faces = len(faces)
    # The hollow jacket has a closed annular cross section. Adding flat discs here
    # would put two overlapping n-gons across its whole bore at the glass foot.
    if not closed_section:
        faces += [tuple(reversed(range(steps))), tuple(range(len(verts)-steps,len(verts)))]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(ob)
    for mat in mats:
        mesh.materials.append(mat)
    for i, p in enumerate(mesh.polygons):
        if i < side_faces:
            band_index = i//steps
            r1,z1 = profile[band_index]
            r2,z2 = profile[band_index+1]
            p.use_smooth = not (abs(z1-z2)<1e-7 and abs(r1-r2)>.06)
            if bands:
                p.material_index = bands[band_index]
    return ob


def line(name, points, r, mat):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = r
    data.bevel_resolution = 3
    s = data.splines.new("POLY")
    s.points.add(len(points)-1)
    for p, co in zip(s.points, points):
        p.co = (*co, 1)
    ob = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(ob)
    data.materials.append(mat)
    return ob


def arc(name, x, y, radius, z, a, b, width, mat):
    steps = max(5, int((b-a)*.48))
    pts = [(x+radius*cos(radians(a+(b-a)*i/steps)), y+radius*sin(radians(a+(b-a)*i/steps)), z)
           for i in range(steps+1)]
    return line(name, pts, width, mat)


def charge(name, key, x, y, bottom, top, top_free, bright=False):
    r = WET_RADIUS
    # Long straight spans terminate with vertical support loops, so normals cannot
    # interpolate the meniscus across the height of the cylindrical wall.
    profile = [(.0001,bottom),(r-.003,bottom),(r,bottom+.001),(r,bottom+.002),
               (r,top-.003),(r,top)]
    if top_free:
        for j in range(17):
            distance = j*.0035
            profile.append((r-distance, top+.017*exp(-distance/.012)))
    else:
        profile.append((r-.001,top))
    profile.extend([(r-.10,top),(.0001,top)])
    ob = lathe(name+" | resin volume",x,y,profile,[medium(key,bright)])
    # A liquid surface reflected by the inner back wall creates a second, enlarged
    # meniscus floating in the air column. Keep the headspace optically clear.
    ob.visible_glossy = False
    if top_free:
        coat = enamel(name+" meniscus",key,.35,.64)
        arc(name+" | meniscus contact",x,y,r-.003,top+.013,0,360,.005,coat).visible_glossy = False
        glint = enamel(name+" surface glint","paper",.45,.88)
        arc(name+" | surface glint",x,y,r-.004,top+.015,-152,-103,.0045,glint).visible_glossy = False


def build_tank(asset,x,y,panel,frame_id):
    prefix = asset + " | "
    rad, ir = RAD, RAD-WALL
    z = DATUM+panel["balances"][asset]*SCALE
    shell = wall_optics(prefix+"optical jacket")
    inner = wall_optics(prefix+"inner AR lining", True)
    # A straight cut lip with a radius smaller than the jacket thickness.
    join_z = DATUM+.0008
    profile = [(ir,join_z), (rad,join_z), (rad,DATUM+.008),(rad,RIM-.009),
               (rad-.002,RIM-.003),(rad-.005,RIM),(ir+.004,RIM),
               (ir+.001,RIM-.002),(ir,RIM-.006),(ir,RIM-.014),
               (ir,DATUM+.01),(ir,join_z)]
    lathe(prefix+"precision sleeve",x,y,profile,[shell,inner,base_optics()],
          [0,0,0,2,2,2,2,2,1,1,1])
    cut = enamel(prefix+"polished rim facet","mute",.20,.63)
    arc(prefix+"ground lip facet",x,y,rad-.005,RIM-.001,0,360,.005,cut)
    foot = [(0.0001,BOTTOM),(rad-.044,BOTTOM),(rad-.018,BOTTOM+.011),
            (rad-.004,BOTTOM+.032),(rad,BOTTOM+.043),(rad,BOTTOM+.052),
            (rad,DATUM-.005),(rad,DATUM-.002),(rad-.003,DATUM),(rad-.01,DATUM),(.0001,DATUM)]
    lathe(prefix+"solid clear foot",x,y,foot,[base_optics()])
    metal = enamel(prefix+"steel hairline","mute",.05,.86)
    arc(prefix+"sole hairline",x,y,rad+.0005,BOTTOM+.054,0,360,.005,metal)
    # A turned bevel near the inside bottom gives the polished base readable depth.
    arc(prefix+"foot interior bevel",x,y,rad-.035,BOTTOM+.085,0,360,.0045,metal)
    etch = enamel(prefix+"platinum scale","mute",.13,.22)
    back_etch = enamel(prefix+"reverse reference etch","mute",.07,.16)
    for division in range(1,27):
        mark_z = DATUM + division*5*SCALE
        if mark_z >= RIM-.06:
            break
        span = 30 if division%10 == 0 else 21 if division%2 == 0 else 9
        arc(prefix+"graduation",x,y,rad+.001,mark_z,-70,-70+span,.0047,etch)
        if division%2 == 0:
            arc(prefix+"reverse graduation",x,y,ir-.001,mark_z,116,116+span*.8,.0048,back_etch)
    is_ratio = panel["method"] == 1 and asset == "QQQ" and frame_id[:2] in {"02","05"}
    split = None
    if asset == "QLD" and panel["qld_profit"] > 0:
        split, top_key = DATUM+panel["qld_principal"]*SCALE, "profit"
    if is_ratio and panel["balances"][asset] > panel["after"][asset]:
        split, top_key = DATUM+panel["after"][asset]*SCALE, "QQQ"
    if split is not None and z > split+.001:
        charge(prefix+"principal",asset,x,y,DATUM+.002,split,False)
        charge(prefix+"tranche",top_key,x,y,split+.0004,z,True,bright=is_ratio)
        seam = enamel(prefix+"interface",top_key,.7,.42)
        arc(prefix+"sharp phase boundary",x,y,WET_RADIUS-.0015,split,0,360,.006,seam).visible_glossy = False
    else:
        charge(prefix+"holding",asset,x,y,DATUM+.002,z,True)
    if is_ratio:
        target = DATUM+panel["after"][asset]*SCALE
        guide = enamel(prefix+"target line","QQQ",1.25,.16)
        arc(prefix+"target",x,y,rad+.006,target,0,360,.008,guide)
        if target > z+.005:
            for azimuth in range(-179,1,22):
                arc(prefix+"gap outline",x,y,rad+.008,(target+z)/2,
                    azimuth,azimuth+11,.008,guide)
            for azimuth in (198,-30):
                for j in range(4):
                    dz = (target-z)/4
                    hx,hy = x+rad*cos(radians(azimuth)),y+rad*sin(radians(azimuth))
                    line(prefix+"dashed shortfall",[(hx,hy,z+j*dz),(hx,hy,z+(j+.55)*dz)],.008,guide)
    if asset == "cash" and panel["method"] in (3,4):
        h = enamel(prefix+"H datum","cash",.85,.3)
        arc(prefix+"reserve H ring",x,y,rad+.015,DATUM+panel["h"]*SCALE,0,360,.011,h)


def setup_lights(scene):
    def strip(name,position,target,w,h,power,tint,specularity=1):
        light = bpy.data.lights.new(name,"AREA")
        light.shape, light.size, light.size_y = "RECTANGLE", w, h
        light.energy, light.color = power, rgb(tint)[:3]
        light.specular_factor = specularity
        ob = bpy.data.objects.new(name,light)
        scene.collection.objects.link(ob)
        ob.location = position
        ob.rotation_euler = (Vector(target)-ob.location).to_track_quat("-Z","Y").to_euler()

    strip("Left silk | optical key",(-4.5,-1.6,3.4),(0,0,1.5),1.25,8.4,285,"paper")
    strip("Right slit | cool edge",(4.4,.8,3.3),(0,0,1.55),.48,7.5,250,"cash")
    strip("Rear left | glass heel",(-4.6,1.25,2.3),(0,0,.5),.29,5.5,145,"paper")
    strip("Overhead | meniscus silk",(.3,3.5,7.8),(0,0,1.4),4.0,2.3,300,"paper")
