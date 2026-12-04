"""Blender 5.3, Cycles/OptiX. Render Stage 3 reference plates from the generated timeline.

blender -b --python-exit-code 1 -P scene/phase3_rig.py -- 01 02 03 04a 04b 05a 05b 05c 05d
Use --proof to render draft-sized images. 02-down is the companion target-line check.
"""
import json
import math
import runpy
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


SCENE_DIR = Path(__file__).resolve().parent
ROOT = SCENE_DIR.parent
sys.path.insert(0, str(SCENE_DIR))
from phase3_material import BOTTOM, DATUM, RAD, RIM, SCALE, build_tank, setup_lights, wall_optics

OUT = ROOT / "work/stage3/plates"
PALETTE = {"QQQ": "6FA8FF", "QLD": "F2B544", "cash": "CFE8E0", "paper": "EDEFF3",
           "mute": "8A93A3", "ink": "07080B", "ground":"0E1117", "red": "FF6B6B"}
Z = Vector((0, 0, 1))
BORE = .144
SLEEVE = BORE + .017
DOSE_RADIUS = BORE * .90
DOSE_HALF_LENGTH = .283


def rgb(key):
    raw = PALETTE[key]
    v = [int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in v)


def finish(name, key, rough, metal=0., emission=0., transmission=0.):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    for socket, value in {"Base Color": (*rgb(key), 1), "Roughness": rough,
                          "Metallic": metal, "Emission Strength": emission,
                          "Emission Color": (*rgb(key), 1), "Transmission Weight": transmission,
                          "IOR": 1.36}.items():
        bsdf.inputs[socket].default_value = value
    return mat


def sleeve_material():
    mat=wall_optics("Clear pressure line | double antireflection coating")
    strips=[n for n in mat.node_tree.nodes if n.type=="VECT_MATH" and n.operation=="DOT_PRODUCT"]
    for node,direction in zip(strips,[(-.22,-.54,.812),(.25,-.43,-.868)]):
        node.inputs[1].default_value=direction
    return mat


from style_v2 import dose_material, cord, cylinder, hollow_pipe, valve, camera, compose, silhouette_mask, cyclorama


def flowing_medium(src, x_start, x_end, phase, miniature):
    """Transparent resin filament with a tapered luminous head along its real 3D path."""
    mat = bpy.data.materials.new("Flow | translucent "+src)
    mat.use_nodes = True
    n, links = mat.node_tree.nodes, mat.node_tree.links
    n.remove(n["Principled BSDF"])
    clear = n.new("ShaderNodeBsdfTransparent")
    coords = n.new("ShaderNodeNewGeometry")
    split = n.new("ShaderNodeSeparateXYZ")
    links.new(coords.outputs["Position"], split.inputs[0])
    s = n.new("ShaderNodeMath")
    s.operation = "MULTIPLY_ADD"
    s.inputs[1].default_value = 1 / (x_end-x_start)
    s.inputs[2].default_value = -x_start / (x_end-x_start)
    links.new(split.outputs["X"],s.inputs[0])
    # At rest the crest is by the receiving ferrule. During flow it travels source to destination.
    shift = n.new("ShaderNodeMath")
    shift.operation = "ADD"
    shift.inputs[1].default_value = .83-phase
    shift.name = "Travelling flow offset"
    links.new(s.outputs[0],shift.inputs[0])
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    values = [(0.,.055),(.28,.13),(.61,.26),(.83,1.),(1.,.38)]
    elements=ramp.color_ramp.elements
    for j,(pos,weight) in enumerate(values):
        element = elements[0] if j==0 else elements[-1] if j==len(values)-1 else elements.new(pos)
        element.position=pos
        element.color=(weight,weight,weight,1.)
    links.new(shift.outputs[0],ramp.inputs[0])
    density = n.new("ShaderNodeVolumeAbsorption")
    density.inputs["Color"].default_value=(*rgb(src),1)
    density.inputs["Density"].default_value=.82
    vol = n.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value=0.
    vol.inputs["Emission Color"].default_value=(*rgb(src),1)
    gain=n.new("ShaderNodeMath")
    gain.operation="MULTIPLY"
    gain.inputs[1].default_value=26. if miniature else 13.
    links.new(ramp.outputs["Color"],gain.inputs[0])
    links.new(gain.outputs[0],vol.inputs["Emission Strength"])
    add=n.new("ShaderNodeAddShader")
    links.new(density.outputs[0],add.inputs[0]); links.new(vol.outputs[0],add.inputs[1])
    links.new(add.outputs[0],n["Material Output"].inputs["Volume"])
    links.new(clear.outputs[0],n["Material Output"].inputs["Surface"])
    return mat


def route(panel, src, dst, pos, mats, capsule=False, miniature=False, offset=0, phase=.83, growth=1., flow_pos=.5):
    x1,y1 = pos[src]
    x2,y2 = pos[dst]
    sign = 1 if x2>x1 else -1
    y_offset = -.18
    # The ferrules penetrate the side wall, with the mouths just below each level.
    z1 = DATUM + SCALE*panel["balances"][src] - .11 + offset
    z2 = DATUM + SCALE*panel["balances"][dst] - .11 + offset
    a = Vector((x1+sign*(RAD-.041),y1+y_offset,z1))
    b = Vector((x2-sign*(RAD-.041),y2+y_offset,z2))
    def path(t):
        k = t*t*(3-2*t)
        return Vector((a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t-.046*math.sin(math.pi*t)**2,a.z+(b.z-a.z)*k))
    bore,outer = (BORE,SLEEVE) if not miniature else (.081,.095)
    pts = hollow_pipe(lambda t: path(t * max(.001, min(1., growth))),outer,bore,mats["sleeve"])
    cord("Flow | "+src+" to "+dst,pts,bore*(.46 if capsule else .74),
         flowing_medium(src,a.x,b.x,phase,miniature))
    for endpoint,sgn in ((a,sign),(pts[-1],-sign)):
        axis = Vector((sgn,0,0))
        cylinder("Turned ferrule",endpoint-.035*axis,endpoint+.050*axis,outer*1.27,mats["silver"])
        cylinder("Sealing bead",endpoint+.051*axis,endpoint+.065*axis,outer*1.10,mats["graphite"])
    t = max(.002,min(growth-.002,flow_pos,.995))
    p = path(t)
    axis = (path(t+.006)-path(t-.006)).normalized()
    if capsule:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=p)
        obj = bpy.context.object
        obj.name = "Fixed D | 90% of bore diameter"
        obj.scale = (DOSE_RADIUS,DOSE_RADIUS,DOSE_HALF_LENGTH)
        obj.rotation_euler = axis.to_track_quat("Z","Y").to_euler()
        obj.data.materials.append(mats["dose"])
        obj.pass_index = 2
        for poly in obj.data.polygons:
            poly.use_smooth=True
    return p,path(.3),path(.7)


def render(name,panel,proof):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene
    frame=name[:2]
    sc.render.engine="CYCLES"
    pref=bpy.context.preferences.addons["cycles"].preferences
    pref.compute_device_type="OPTIX"
    pref.refresh_devices()
    for device in pref.devices:
        device.use=device.type=="OPTIX"
    if not any(d.use and d.type=="OPTIX" for d in pref.devices):
        raise RuntimeError("OptiX is unavailable")
    sc.cycles.device="GPU"
    sc.cycles.samples=32 if proof else 384
    sc.cycles.adaptive_min_samples=24 if proof else 96
    sc.cycles.adaptive_threshold=.008
    sc.cycles.use_denoising=True
    sc.cycles.denoiser="OPTIX"
    sc.cycles.max_bounces=20
    sc.cycles.transmission_bounces=14
    sc.cycles.transparent_max_bounces=20
    sc.cycles.glossy_bounces=8
    sc.cycles.sample_clamp_indirect=4
    sc.view_settings.view_transform="AgX"
    sc.render.image_settings.file_format="PNG"
    sc.render.image_settings.color_mode="RGB"
    sc.render.resolution_percentage=70 if proof else 100
    w,h=(1000,340) if frame=="04" else (440,320) if frame=="05" else (1080,750)
    cam,optics=camera(sc,name,w,h)
    sc.world=bpy.data.worlds.new("Dark studio")
    sc.world.use_nodes=True
    bg=sc.world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value=(*rgb("mute"),1)
    bg.inputs["Strength"].default_value=.13
    floor=finish("Polished charcoal stage","ink",.31,.17)
    floor_bsdf=floor.node_tree.nodes["Principled BSDF"]
    floor_bsdf.inputs["Specular IOR Level"].default_value=.19
    floor_bsdf.inputs["Emission Color"].default_value=(*rgb("ground"),1)
    floor_bsdf.inputs["Emission Strength"].default_value=.65
    sweep=cyclorama(floor)
    setup_lights(sc)
    mats={"sleeve":sleeve_material(),"silver":finish("Nickel ferrule","mute",.20,.82),
          "graphite":finish("Compression seal","ink",.25,.52),"stop":finish("Locked indicator","red",.19,.25,.65),
          "dose":dose_material()}
    radius_x=2.22 if frame not in ("04","05") else (2.38 if frame=="04" else 2.15)
    pos={"QQQ":(-radius_x,0),"QLD":(0,0),"cash":(radius_x,0)}
    if "QLD" not in panel["balances"]:
        pos={"QQQ":(-1.57,0),"cash":(1.57,0)}
    dim = frame=="03" or name=="05b"
    dose=frame in ("03","04")
    for asset,(x,y) in pos.items():
        build_tank(asset,x,y,panel,name)
    def project(pt):
        v=world_to_camera_view(sc,cam,Vector(pt))
        return [round(w*v.x,2),round(h*(1-v.y),2)]
    anchors={"size":[w,h],"optics":optics,"vessels":{},"routes":[]}
    for asset,(x,y) in pos.items():
        q=lambda z:project((x,y-RAD,z))
        info={"base":q(BOTTOM),"rim":q(RIM),"level":q(DATUM+SCALE*panel["balances"][asset])}
        info["bounds"]=[project((x-RAD-.03,y,RIM)),project((x+RAD+.03,y-RAD,BOTTOM))]
        if asset=="cash" and (frame=="04" or name in ("05c","05d")):
            info["h"]=project((x+RAD,y,DATUM+SCALE*panel["h"]))
        if asset=="QQQ" and panel["method"]==1:
            info["target"]=project((x-RAD,y,DATUM+SCALE*panel["after"][asset]))
            info["target_right"]=project((x+RAD,y,DATUM+SCALE*panel["after"][asset]))
            info["level_right"]=project((x+RAD,y,DATUM+SCALE*panel["balances"][asset]))
        anchors["vessels"][asset]=info
    move=panel["transfer"]
    if frame!="01":
        links=[(move["source"],move["destination"],0)]
        if name in ("05a","05b"):
            links=[(move["source"],move["destination"],.23),(move["destination"],move["source"],-.23)]
        for src,dst,offset in links:
            p,start,end=route(panel,src,dst,pos,mats,capsule=dose,miniature=frame=="05",offset=offset)
            anchors["routes"].append(dict(source=src,destination=dst,center=project(p),start=project(start),end=project(end)))
            if dose:
                anchors["capsule"]=project(p)
                anchors["capsule_geometry"]=dict(bore_diameter=2*BORE,diameter=2*DOSE_RADIUS,length=2*DOSE_HALF_LENGTH)
    if name in ("04b","05c"):
        anchors["valve"]=project(valve(pos,panel,mats))
    # A flag on the cyclorama keeps the illuminated studio cards off its surface.
    # It still receives environment and indirect light, shadows and product reflections.
    products=bpy.data.collections.new("Studio lamps | product receivers")
    for obj in list(sc.objects):
        if obj.type in ("MESH","CURVE") and obj!=sweep:
            products.objects.link(obj)
    for lamp in (obj for obj in sc.objects if obj.type=="LIGHT"):
        lamp.light_linking.receiver_collection=products
    if dim or dose:
        pct=sc.render.resolution_percentage/100
        width,height=int(w*pct),int(h*pct)
        matte,dose_matte=None,None
        if dim:
            x,y=pos["QQQ"]
            coords=[(x+RAD*math.cos(k*math.tau/120),y+RAD*math.sin(k*math.tau/120),z)
                    for z in (BOTTOM,RIM) for k in range(120)]
            matte=silhouette_mask(sc,cam,coords,width,height)
        if dose:
            bead=next(o for o in sc.objects if o.pass_index==2)
            bpy.context.view_layer.update()
            coords=[bead.matrix_world@v.co for i,v in enumerate(bead.data.vertices) if i%4==0]
            dose_matte=silhouette_mask(sc,cam,coords,width,height)
        compose(sc,matte,dose_matte)
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/(name+".json")).write_text(json.dumps(anchors,indent=2),encoding="utf-8")
    sc.render.filepath=str(OUT/(name+("-proof" if proof else "")+".png"))
    bpy.ops.render.render(write_still=True)


if __name__=="__main__":
    timeline=json.loads((ROOT/"timeline.json").read_text(encoding="utf-8-sig"))
    if timeline!=runpy.run_path(str(ROOT/"numbers.py"))["timeline"]():
        raise ValueError("timeline differs from numbers.py")
    panels={}
    for label,entry in timeline["style_frames_v2"].items():
        for index,panel in enumerate(entry["panels"]):
            key=label+chr(97+index) if len(entry["panels"])>1 else label
            panels[key]=panel
    args=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    ids=[a for a in args if a!="--proof"] or list(panels)
    panels["02-down"]=timeline["scenarios"]["ratio_down"]
    for key in ids:
        render(key,panels[key],"--proof" in args)
