"""Stage 3 optical medium, precision marks, meniscus and amount boundaries."""
from math import cos, exp, radians, sin
from material_v2 import (
    BOTTOM, DATUM, RIM, RAD, SCALE, WALL, WET_RADIUS, rgb, enamel, material,
    wall_optics, base_optics, lathe, arc, line, setup_lights,
)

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
    amp.inputs[1].default_value = {"cash":.36, "QLD":.67, "QQQ":.75, "profit":1.0}[key] * (1.4 if bright else 1)
    l.new(ramp.outputs[0],amp.inputs[0])
    # Boost direct viewing only; secondary paths into the foot and floor retain their previous exposure.
    ray = n.new("ShaderNodeLightPath")
    direct = n.new("ShaderNodeMath")
    direct.operation = "MULTIPLY_ADD"
    direct.inputs[1].default_value = .25
    direct.inputs[2].default_value = 1.
    l.new(ray.outputs["Is Camera Ray"], direct.inputs[0])
    boost = n.new("ShaderNodeMath")
    boost.operation = "MULTIPLY"
    l.new(direct.outputs[0], boost.inputs[0])
    l.new(amp.outputs[0], boost.inputs[1])
    l.new(boost.outputs[0], glow.inputs["Emission Strength"])
    add = n.new("ShaderNodeAddShader")
    l.new(absorp.outputs[0], add.inputs[0])
    l.new(glow.outputs[0], add.inputs[1])
    l.new(add.outputs[0], out.inputs["Volume"])
    return mat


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
    for division in range(1,27):
        mark_z = DATUM + division*5*SCALE
        if mark_z >= RIM-.06:
            break
        major = division % 4 == 0
        if frame_id.startswith("05") and not major:
            continue
        span = 32 if major else 8
        arc(prefix+"rear graduation",x,y,ir-.001,mark_z,116,116+span,
            .006 if major else .0037,etch)
    is_ratio = panel["method"] == 1 and asset == "QQQ" and frame_id[:2] in {"02","05"}
    split = None
    if asset == "QLD" and panel["qld_profit"] > 0:
        split, top_key = DATUM+panel["qld_principal"]*SCALE, "profit"
    if is_ratio and panel["balances"][asset] > panel["after"][asset]:
        split, top_key = DATUM+panel["after"][asset]*SCALE, "QQQ"
    if split is not None and z > split+.001:
        charge(prefix+"principal",asset,x,y,DATUM+.002,split,False)
        charge(prefix+"tranche",top_key,x,y,split+.0004,z,True,bright=is_ratio)
        if not is_ratio:
            # One subdued front interface arc, without a second luminous ellipse.
            seam = enamel(prefix+"phase interface","QLD",.005,.04)
            arc(prefix+"phase boundary",x,y,WET_RADIUS-.002,split,-168,-12,
                .0018,seam).visible_glossy = False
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
        h = enamel(prefix+"H datum","mute",.12,.20)
        arc(prefix+"reserve H ring",x,y,rad+.015,DATUM+panel["h"]*SCALE,0,360,.011,h)


