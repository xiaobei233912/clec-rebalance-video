"""Blender 5.3, Cycles/OptiX. Render V2 plates from the generated timeline.

blender -b --python-exit-code 1 -P scene/style_v2.py -- 01 02 03 04a 04b 05a 05b 05c 05d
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
from material_v2 import BOTTOM, DATUM, RAD, RIM, SCALE, build_tank, setup_lights, wall_optics

OUT = ROOT / "work/v2/plates"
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


def dose_material():
    mat=finish("D | luminous calibrated resin","cash",.10,.06,.8,.48)
    nodes,links=mat.node_tree.nodes,mat.node_tree.links
    bs=nodes["Principled BSDF"]
    bs.inputs["Coat Weight"].default_value=.55
    bs.inputs["Coat Roughness"].default_value=.10
    # Rounded edges read darker and more transmissive than the softly luminous core.
    layer=nodes.new("ShaderNodeLayerWeight")
    layer.inputs["Blend"].default_value=.45
    level=nodes.new("ShaderNodeMapRange")
    level.inputs["To Min"].default_value=1.68
    level.inputs["To Max"].default_value=.15
    links.new(layer.outputs["Facing"],level.inputs["Value"])
    links.new(level.outputs[0],bs.inputs["Emission Strength"])
    return mat


def cord(name, pts, radius, mat):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution = radius, 4
    data.use_fill_caps = True
    spl = data.splines.new("POLY")
    spl.points.add(len(pts)-1)
    for pt, p in zip(spl.points, pts):
        pt.co = (*p, 1)
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def cylinder(name, start, end, radius, mat):
    axis = end-start
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=axis.length, location=(start+end)/2)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = axis.to_track_quat("Z","Y").to_euler()
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    bevel = obj.modifiers.new("Machined edge", "BEVEL")
    bevel.width, bevel.segments = .009, 3
    return obj


def hollow_pipe(path, outer, bore, material):
    points = [path(i/84) for i in range(85)]
    sections = [(p, outer, i) for i,p in enumerate(points)]
    sections += [(points[i], bore, i) for i in reversed(range(len(points)))]
    verts, faces, n = [], [], 48
    for k,(p,r,i) in enumerate(sections):
        axis = (points[min(i+1,84)]-points[max(0,i-1)]).normalized()
        u = axis.cross(Z).normalized()
        v = axis.cross(u)
        for j in range(n):
            a = j*math.tau/n
            verts.append(tuple(p + r*(u*math.cos(a)+v*math.sin(a))))
            row = (k+1)%len(sections)
            faces.append((k*n+j,k*n+(j+1)%n,row*n+(j+1)%n,row*n+j))
    mesh = bpy.data.meshes.new("Thin pressure line")
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    obj = bpy.data.objects.new("Polished transfer sleeve",mesh)
    bpy.context.collection.objects.link(obj)
    mesh.materials.append(material)
    for p in mesh.polygons:
        p.use_smooth = True
    return points


def route(panel, src, dst, pos, mats, capsule=False, miniature=False, offset=0):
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
    pts = hollow_pipe(path,outer,bore,mats["sleeve"])
    cord("Flow | "+src+" to "+dst,pts,bore*(.43 if capsule else .73),mats["flow_"+src])
    for endpoint,sgn in ((a,sign),(b,-sign)):
        axis = Vector((sgn,0,0))
        cylinder("Turned ferrule",endpoint-.035*axis,endpoint+.050*axis,outer*1.27,mats["silver"])
        cylinder("Sealing bead",endpoint+.051*axis,endpoint+.065*axis,outer*1.10,mats["graphite"])
    t = .5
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
    elif miniature:
        # A conical sight insert indicates flow direction, even on the paired return channel.
        bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=.111, radius2=.0, depth=.28, location=p)
        obj = bpy.context.object
        obj.name = "Directional sight insert | "+src+" to "+dst
        obj.rotation_euler = axis.to_track_quat("Z","Y").to_euler()
        obj.data.materials.append(mats["arrow_"+src])
        for poly in obj.data.polygons:
            poly.use_smooth = len(poly.vertices)==3
    return p,path(.3),path(.7)


def valve(pos,panel,mats):
    x,y=pos["cash"]
    level = DATUM+SCALE*panel["balances"]["cash"]-.14
    start = Vector((x-RAD*.72,y-RAD*.63,level))
    axis = Vector((-.55,-.84,0)).normalized()
    cylinder("Shut-off valve body",start,start+axis*.15,.185,mats["silver"])
    cylinder("Locked seat",start+axis*.15,start+axis*.19,.15,mats["graphite"])
    q = start+axis*.235
    lateral = Vector((axis.y,-axis.x,0))
    cord("Vermilion sealing ring",
         [q+.163*(math.cos(i*math.tau/96)*lateral+math.sin(i*math.tau/96)*Z) for i in range(97)],
         .028,mats["stop"])
    cord("Closed shutter", [q-.122*lateral-.122*Z,q+.122*lateral+.122*Z],.034,mats["stop"])
    return q


def silhouette_mask(scene,cam,coords,width,height):
    """Coverage matte for optics that transmit their object index stochastically."""
    projected=[world_to_camera_view(scene,cam,Vector(co)) for co in coords]
    points=[(uv.x*width,uv.y*height) for uv in projected]
    corners=sorted(set(points))
    def half(seq):
        chain=[]
        for p in seq:
            while len(chain)>=2:
                a,b=chain[-2:]
                if (b[0]-a[0])*(p[1]-a[1])>(b[1]-a[1])*(p[0]-a[0]):
                    break
                chain.pop()
            chain.append(p)
        return chain[:-1]
    hull=half(corners)+half(reversed(corners))
    xs=np.arange(width,dtype=np.float32)+.5
    ys=np.arange(height,dtype=np.float32)[:,None]+.5
    value=np.ones((height,width),np.float32)
    for a,b in zip(hull,hull[1:]+hull[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1]
        edge=(dx*(ys-a[1])-dy*(xs-a[0]))/math.hypot(dx,dy)
        np.minimum(value,edge+.5,out=value)
    np.clip(value,0,1,out=value)
    pixels=np.ones((height,width,4),np.float32)
    pixels[:,:,:3]=value[:,:,None]
    image=bpy.data.images.new("Projected optical coverage",width,height,alpha=False,float_buffer=True)
    image.colorspace_settings.name="Non-Color"
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    return image


def compose(scene,matte,dose_matte):
    # The 30% grade is applied after the AgX display transform to all visible QQQ surfaces.
    # Only the projected capsule footprint sends energy into the localized glow.
    tree=bpy.data.node_groups.new("Isolated product grade", "CompositorNodeTree")
    scene.compositing_node_group=tree
    tree.interface.new_socket(name="Image",in_out="OUTPUT",socket_type="NodeSocketColor")
    nodes,links=tree.nodes,tree.links
    render=nodes.new("CompositorNodeRLayers")
    def mask(image):
        source=nodes.new("CompositorNodeImage")
        source.image=image
        return source.outputs["Image"]
    def mix(mode,a,b,factor):
        node=nodes.new("ShaderNodeMix")
        node.data_type="RGBA"
        node.blend_type=mode
        for name,value in (("A",a),("B",b),("Factor",factor)):
            sock=next(s for s in node.inputs if s.name==name and s.enabled)
            if isinstance(value,bpy.types.NodeSocket):
                links.new(value,sock)
            else:
                sock.default_value=value
        return next(out for out in node.outputs if out.enabled)
    def convert(source,start,end):
        node=nodes.new("CompositorNodeConvertColorSpace")
        node.from_color_space,node.to_color_space=start,end
        links.new(source,node.inputs[0])
        return node.outputs[0]
    source=render.outputs["Image"]
    if dose_matte:
        masked=mix("MIX",(0,0,0,1),source,mask(dose_matte))
        glare=nodes.new("CompositorNodeGlare")
        glare.inputs["Type"].default_value="Fog Glow"
        glare.inputs["Threshold"].default_value=.35
        glare.inputs["Size"].default_value=.20
        glare.inputs["Strength"].default_value=.32
        links.new(masked,glare.inputs["Image"])
        source=mix("ADD",source,glare.outputs["Glare"],1.)
    if matte:
        display=convert(source,"Linear Rec.709","AgX Base sRGB")
        display=mix("MULTIPLY",display,(.70,.70,.70,1),mask(matte))
        source=convert(display,"sRGB","Linear Rec.709")
        scene.view_settings.view_transform="Standard"
    links.new(source,nodes.new("NodeGroupOutput").inputs[0])


def cyclorama(material):
    profile=[(-70,0),(12,0)]
    for k in range(1,49):
        angle=math.pi*.5*k/48
        profile.append((12+8*math.sin(angle),8*(1-math.cos(angle))))
    profile.append((20,55))
    verts=[(x,y,z) for y,z in profile for x in (-130,130)]
    faces=[(2*i,2*i+1,2*i+3,2*i+2) for i in range(len(profile)-1)]
    mesh=bpy.data.meshes.new("Continuous studio sweep")
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    obj=bpy.data.objects.new("Horizonless reflection stage",mesh)
    bpy.context.collection.objects.link(obj)
    mesh.materials.append(material)
    for poly in mesh.polygons:
        poly.use_smooth=True
    return obj


def camera(scene,name,w,h):
    frame=name[:2]
    lens,angle,width,aim_x = {"01":(92,9,7.90,.245),"02":(100,6,7.65,.13),
                              "03":(96,7,7.9,.24),"04":(105,5,12.30,.05),
                              "05":(86,17,6.70,.0)}[frame]
    data=bpy.data.cameras.new("Instrument optic")
    data.lens,data.sensor_fit,data.sensor_width=lens,"HORIZONTAL",36.
    if frame=="05":
        data.type,data.ortho_scale="ORTHO",width
    distance=width*lens/36
    target=Vector((aim_x,0,1.78))
    pitch=math.radians(angle)
    # Zero roll and zero azimuth. Telecentric summary keeps parallel barrel walls.
    obj=bpy.data.objects.new("Studio camera",data)
    bpy.context.collection.objects.link(obj)
    obj.location=target+distance*Vector((0,-math.cos(pitch),math.sin(pitch)))
    obj.rotation_euler=(target-obj.location).to_track_quat("-Z","Y").to_euler()
    data.dof.use_dof = frame!="05"
    data.dof.focus_distance=distance-.1
    data.dof.aperture_fstop=7.1
    data.dof.aperture_blades=9
    scene.camera=obj
    scene.render.resolution_x,scene.render.resolution_y=w,h
    bpy.context.view_layer.update()
    return obj,dict(focal_mm=None if frame=="05" else lens,
                    projection="orthographic" if frame=="05" else "perspective",
                    elevation_deg=angle,azimuth_deg=0,f_stop=None if frame=="05" else 7.1,
                    image_width_units=width)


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
    for key in ("QQQ","QLD","cash"):
        mats["flow_"+key]=finish("Flowing "+key,key,.16,.03,.42,.43)
        mats["arrow_"+key]=finish("Directional marker "+key,key,.18,.06,1.15,.12)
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
