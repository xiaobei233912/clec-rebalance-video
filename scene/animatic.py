"""Render physically sampled, timeline-driven Cycles motion plates for the animatic.

blender -b -t 4 --python-exit-code 1 -P scene/animatic.py -- [opening ratio_up ...]
Each index.json describes native panel pixels, projected anchors and sampled state u.
"""
from copy import deepcopy
import json
import math
from pathlib import Path
import runpy
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import phase3_rig as rig
import phase3_material as optics

OUT = ROOT / "work/v3/anim"
BRANCHES = ("defense_high", "defense_low", "active_high", "active_low")
MAIN = ("ratio_up", "ratio_down", "smart_up", "smart_down")
CASES = MAIN + BRANCHES
RACKS = ("setup_QQQ", "setup_QLD", "setup_cash", "setup_front")
SETUPS = ("setup", *RACKS, "setup_P", "setup_D", "setup_H")
SUMMARIES = tuple(f"summary{i}" for i in range(1, 5))
ALL = (["opening_full", *SETUPS, *SUMMARIES] + list(CASES) +
       [k + "_market" for k in MAIN] + [k + s for k in CASES for s in ("_grow", "_release")] + ["cash77"])


def smoother(t):
    t = min(1., max(0., t))
    return t * t * (3. - 2. * t)


def lerp(a, b, t):
    return a + (b - a) * t


def state(timeline, key, u):
    mode = "transfer"
    case = key
    for suffix in ("market", "grow", "release"):
        if key.endswith("_" + suffix):
            case, mode = key.rsplit("_", 1)
    if key in SUMMARIES:
        reference = timeline["style_frames_v2"]["05"]["panels"][SUMMARIES.index(key)]
        return deepcopy(reference), "05" + "abcd"[SUMMARIES.index(key)], "summary"
    if case in CASES:
        source = timeline["scenarios"][case]
        a, b = ((source["opening"], source["before"]) if mode == "market" else
                (source["before"], source["after"]))
        progress = 0 if mode == "grow" else 1 if mode == "release" else u
        panel = deepcopy(source)
        panel["balances"] = {k: lerp(a[k], b[k], progress) for k in a}
        if mode == "market" and source["method"] == 1:
            # While the market moves, the 70/30 datum follows current total NAV.
            # At year end it coincides exactly with the audited rebalance target.
            total = sum(panel["balances"].values())
            target = total * timeline["parameters"]["qqq_target_weight"]
            panel["after"] = {"QQQ": target, "cash": total - target}
        if "QLD" in a:
            principal = source["qld_principal"]
            panel["qld_profit"] = max(0, panel["balances"]["QLD"] - principal) if source["annual_pct"] > 0 else 0
            panel["qld_principal"] = panel["balances"]["QLD"] - panel["qld_profit"]
        if mode != "market":
            assert abs(sum(panel["balances"].values()) - source["total"]) < 1e-7
        camera = ("02" if case.startswith("ratio") else "03" if case.startswith("smart")
                  else "04b" if case == "defense_low" else "04a")
        return panel, camera, mode
    p = deepcopy(timeline["scenarios"]["smart_up"])
    if key == "cash77":
        p["balances"] = {"cash": timeline["film"]["cash_reference_example"]}
        p["method"] = 4
    if key == "setup_H":
        p["method"] = 3
    return p, "01", "opening" if key in ("opening", "opening_full") else "setup"


def camera_at(scene, cam, target, dist, pitch, azimuth, focus, fstop):
    pitch, az = math.radians(pitch), math.radians(azimuth)
    offset = Vector((math.sin(az)*math.cos(pitch), -math.cos(az)*math.cos(pitch), math.sin(pitch)))
    cam.location = Vector(target) + dist * offset
    cam.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
    cam.data.dof.focus_distance = (cam.location-Vector(focus)).length
    cam.data.dof.aperture_fstop = fstop
    bpy.context.view_layer.update()


def animate_camera(sc, cam, frame, key, u, phase, pos, surface):
    if phase == "opening":
        # Follow the drop into the QLD cylinder, then dolly back to the three vessels.
        impact = .37
        fall = min(1., u/impact)
        gap = (3.85 if key=="opening_full" else 1.45) * (1. - fall**2)
        zoom = smoother((u-.38)/.62)
        dist = lerp(2.85, 7.9*92/36, zoom)
        # Let the drop travel downward within the tracking shot. The glass rises
        # into view before contact, where camera and physical surface coincide.
        lead = .26*(1.-fall) if key=="opening_full" else 0.
        target = (lerp(0, .245, zoom), 0, lerp(surface + gap - lead, 1.78, zoom))
        camera_at(sc, cam, target, dist, lerp(17,9,zoom), lerp(-7,0,zoom), (0,0,surface+gap), lerp(3.4,7.1,zoom))
        if key=="opening_full":
            # Horizontal sensor fit preserves magnification on the portrait canvas.
            # At the wide end the plane of interest matches the normal stage band.
            cam.data.shift_y = -(.5*960 - (176+.5*375))/540 * zoom
            bpy.context.view_layer.update()
        return
    if key in RACKS:
        symbols = (None, "QQQ", "QLD", "cash", None)
        n = RACKS.index(key)
        def preset(symbol):
            if symbol is None:
                return (.245, 7.9*92/36, 0, .245, 1.78, 7.1)
            x = pos[symbol][0]
            return (lerp(.245,x,.105), 7.9*92/36*.92, -x*2.25, x, 1.86, 1.2)
        previous, dest = preset(symbols[n]), preset(symbols[n+1])
        aim,dist,az,fx,fz,ap=[lerp(a,b,u) for a,b in zip(previous,dest)]
        # A brief soft pull in the focus plane bridges between instruments.
        # Both endpoints exactly meet the adjoining rack's pose and focus.
        pull = .95*math.sin(math.pi*u)**2
        camera_at(sc,cam,(aim,0,1.78),dist,9,az,(fx,-pull,fz),ap)
    elif key.startswith("setup_"):
        symbol = key[6:]
        asset = {"P":"QLD","D":"cash","H":"cash"}.get(symbol,symbol)
        x, y = pos[asset]
        zoom = .13 if symbol in ("P","D","H") else .09
        target = (lerp(.245, x, zoom), y, 1.78)
        camera_at(sc,cam,target,7.9*92/36*(1-zoom),9,0,(x,y,1.88),2.7)
    elif key == "cash77":
        camera_at(sc,cam,(0,0,1.7),14.1,8,0,(0,0,2),5)
    elif phase == "transfer" and key.startswith("active"):
        # A modest physical dolly during the rerouting beat.
        d = (cam.location - Vector((.05,0,1.78))).length
        camera_at(sc,cam,(.05,0,1.78),d*(1-.025*u),5,0,(0,0,1.78),7.1)
    elif phase == "release" and key.startswith("active"):
        d = (cam.location - Vector((.05,0,1.78))).length
        camera_at(sc,cam,(.05,0,1.78),d*(1-.025*(1-u)),5,0,(0,0,1.78),7.1)


def add_opening_effects(surface,u,fall_height):
    impact = .37
    if u < impact:
        fall = u/impact
        z = surface+fall_height*(1-fall*fall)+.035
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,location=(0,0,z))
        drop=bpy.context.object
        drop.name="Amber drop"
        stretch = 1 + .20*fall**2
        drop.scale=(.051/math.sqrt(stretch),.051/math.sqrt(stretch),.073*stretch)
        for v in drop.data.vertices:
            v.co.x *= 1-.28*max(0,v.co.z)
            v.co.y *= 1-.28*max(0,v.co.z)
            v.co.z += .28*max(0,v.co.z)**2
        for face in drop.data.polygons:
            face.use_smooth=True
        drop.data.materials.append(rig.finish("Amber drop optic","QLD",.09,.03,.65,.70))
    else:
        local=(u-impact)/.18
        for i in range(2):
            t=local-.18*i
            if 0<t<1:
                radius=.03+.54*t
                mat=optics.enamel("Transient wetting reflection","profit",.35*(1-t))
                optics.arc("Impact ripple",0,0,radius,surface+.012,0,360,.007*(1-t)+.0006,mat)


def settle_surface(asset, x, y, level, u):
    """One damped, travelling tilt on the free surface at the end of the grid."""
    t = (u-.68)/.32
    if not 0 < t < 1:
        return
    amplitude = .023 * math.sin(math.pi*t)**2 * math.sin(2*math.pi*t)
    for obj in bpy.context.scene.objects:
        if not obj.name.startswith(asset+" | "):
            continue
        if obj.type == "MESH" and "resin volume" in obj.name:
            for v in obj.data.vertices:
                if v.co.z >= level-.004:
                    v.co.z += amplitude*math.sin((v.co.x-x)*2.1 + (v.co.y-y)*.7)
        elif obj.type == "CURVE" and ("meniscus contact" in obj.name or "surface glint" in obj.name):
            for spline in obj.data.splines:
                for p in spline.points:
                    p.co.z += amplitude*math.sin((p.co.x-x)*2.1 + (p.co.y-y)*.7)


def render_sample(tl, key, u, filepath, level_height=None):
    panel,frame,phase = state(tl,key,u)
    if level_height is None:
        def level_height(asset, amount):
            return optics.DATUM + optics.SCALE * amount
    if key=="opening_full":
        w,h=540,960
    elif frame.startswith("05"):
        w,h=220,160
    elif frame.startswith("04"):
        w,h=500,170
    else:
        w,h=540,375
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene
    sc.render.engine="CYCLES"
    pref=bpy.context.preferences.addons["cycles"].preferences
    pref.compute_device_type="OPTIX"
    pref.refresh_devices()
    for d in pref.devices:
        d.use=d.type=="OPTIX"
    sc.cycles.device="GPU"
    sc.cycles.samples=16
    sc.cycles.use_denoising=True
    sc.cycles.denoiser="OPTIX"
    sc.cycles.use_adaptive_sampling=False
    sc.cycles.max_bounces=12
    sc.cycles.transparent_max_bounces=16
    sc.cycles.transmission_bounces=8
    sc.cycles.glossy_bounces=4
    sc.cycles.sample_clamp_indirect=4
    sc.cycles.seed=31
    sc.view_settings.view_transform="AgX"
    cam, optics_info=rig.camera(sc,frame,w,h)
    sc.world=bpy.data.worlds.new("Optical studio")
    sc.world.use_nodes=True
    bg=sc.world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value=(*rig.rgb("mute"),1)
    bg.inputs["Strength"].default_value=.13
    floor=rig.finish("Studio floor","ink",.31,.17)
    bsdf=floor.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Specular IOR Level"].default_value=.19
    bsdf.inputs["Emission Color"].default_value=(*rig.rgb("ground"),1)
    bsdf.inputs["Emission Strength"].default_value=.65
    backdrop=rig.cyclorama(floor)
    rig.setup_lights(sc)
    span=2.15 if frame[:2]=="05" else 2.38 if frame[:2]=="04" else 2.22
    pos={"QQQ":(-span,0),"QLD":(0,0),"cash":(span,0)}
    if "QLD" not in panel["balances"]:
        pos={"QQQ":(-1.57,0),"cash":(1.57,0)} if "QQQ" in panel["balances"] else {"cash":(0,0)}
    surface=optics.DATUM+optics.SCALE*panel["balances"].get("QLD",0)
    animate_camera(sc,cam,frame,key,u,phase,pos,surface)
    for k,(x,y) in pos.items():
        rig.build_tank(k,x,y,panel,frame)
        if phase=="summary":
            settle_surface(k,x,y,level_height(k,panel["balances"][k]),u)
    if phase=="opening":
        add_opening_effects(surface,u,3.85 if key=="opening_full" else 1.45)
    if key=="setup_D":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,location=(1.14,-.04,2.15))
        bead=bpy.context.object
        bead.scale=(rig.DOSE_HALF_LENGTH,rig.DOSE_RADIUS,rig.DOSE_RADIUS)
        bead.rotation_euler.y=-.48
        bead.data.materials.append(rig.dose_material())
        for f in bead.data.polygons: f.use_smooth=True

    def project(pt):
        uv=world_to_camera_view(sc,cam,Vector(pt))
        return [round(w*uv.x,3), round(h*(1-uv.y),3)]
    anchors={"size":[w,h],"vessels":{},"routes":[]}
    for k,(x,y) in pos.items():
        level=level_height(k,panel["balances"][k])
        v={"rim":project((x,y-rig.RAD,rig.RIM)),"base":project((x,y-rig.RAD,rig.BOTTOM)),
           "level":project((x,y-rig.RAD,level)),"level_right":project((x+rig.RAD,y,level)),
           "bounds":[project((x-rig.RAD-.03,y,rig.RIM)),project((x+rig.RAD+.03,y-rig.RAD,rig.BOTTOM))]}
        if k=="cash" and panel["method"] in (3,4):
            v["h"]=project((x+rig.RAD,y,level_height(k,panel["h"])))
        if k=="QQQ" and panel["method"]==1:
            target=optics.DATUM+optics.SCALE*panel["after"][k]
            v.update(target=project((x-rig.RAD,y,target)),target_right=project((x+rig.RAD,y,target)))
        anchors["vessels"][k]=v
    move=panel["transfer"]
    growth=u if phase=="grow" else 1-u if phase=="release" else 1
    dose=(phase=="transfer" and panel["annual_pct"]<0 and panel["method"]!=1)
    if phase in ("transfer","grow","release","summary") and growth>.001:
        mats={"sleeve":rig.sleeve_material(),"silver":rig.finish("Nickel","mute",.20,.82),
              "graphite":rig.finish("Compression gasket","ink",.25,.52),"dose":rig.dose_material()}
        links=[(move["source"],move["destination"],0)]
        if key in ("summary1","summary2"):
            links=[(move["source"],move["destination"],.23),(move["destination"],move["source"],-.23)]
        for src,dst,offset in links:
            crest=lerp(.10,.91,u) if phase in ("transfer","summary") else .10 if phase=="grow" else .91
            bead,start,end=rig.route(panel,src,dst,pos,mats,capsule=dose,miniature=phase=="summary",
                                     offset=offset,phase=crest,growth=growth,flow_pos=u)
            anchors["routes"].append(dict(source=src,destination=dst,center=project(bead),start=project(start),end=project(end)))
            if dose: anchors["capsule"]=project(bead)
    if key=="setup_D": anchors["capsule"]=project((1.14,-.04,2.15))
    if key.startswith("defense_low") or key=="summary3":
        mats={"silver":rig.finish("Nickel","mute",.20,.82),"graphite":rig.finish("Graphite","ink",.25,.52),
              "stop":rig.finish("Closed valve","red",.19,.25,.65)}
        anchors["valve"]=project(rig.valve(pos,panel,mats))
    receivers=bpy.data.collections.new("Optical studio instruments")
    for obj in list(sc.objects):
        if obj.type in ("CURVE","MESH") and obj!=backdrop: receivers.objects.link(obj)
    for light in [o for o in sc.objects if o.type=="LIGHT"]:
        light.light_linking.receiver_collection=receivers
    dim=(key.startswith("smart_") and phase not in ("market",)) or key=="summary2"
    if dim or dose:
        matte=None
        if dim:
            x,y=pos["QQQ"]
            coords=[(x+rig.RAD*math.cos(i*math.tau/96),y+rig.RAD*math.sin(i*math.tau/96),z)
                    for z in (rig.BOTTOM,rig.RIM) for i in range(96)]
            matte=rig.silhouette_mask(sc,cam,coords,w,h)
        dmask=None
        if dose:
            ob=next(o for o in sc.objects if o.pass_index==2)
            bpy.context.view_layer.update()
            dmask=rig.silhouette_mask(sc,cam,[ob.matrix_world@v.co for i,v in enumerate(ob.data.vertices) if i%8==0],w,h)
        rig.compose(sc,matte,dmask)
    sc.render.image_settings.file_format="PNG"
    sc.render.image_settings.color_mode="RGB"
    sc.render.resolution_percentage=100
    sc.render.filepath=str(filepath)
    bpy.ops.render.render(write_still=True)
    return anchors,dict(panel["balances"])


def sample_count(k):
    if k in ("opening","opening_full"): return 57
    if k in RACKS: return 13
    if k in SETUPS or k=="cash77": return 1
    if k.endswith(("_grow","_release")): return 9
    if k in SUMMARIES: return 17
    if k.endswith("_market"): return 17
    return 25


def main():
    selection=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else ALL
    force = "--force" in selection
    selection = [k for k in selection if k != "--force"]
    sample_range = None
    for option in list(selection):
        if option.startswith("--range="):
            sample_range = [int(value) for value in option.split("=")[1].split(":")]
            selection.remove(option)
    tl=json.loads((ROOT/"timeline.json").read_text(encoding="utf-8-sig"))
    assert tl==runpy.run_path(str(ROOT/"numbers.py"))["timeline"]()
    for key in selection:
        dest=OUT/key
        dest.mkdir(exist_ok=True,parents=True)
        count=sample_count(key)
        entries=[]
        for i in range(count):
            unit=i/(count-1) if count>1 else 0.
            png=dest/f"{i:03}.png"
            meta=png.with_suffix(".json")
            fresh = force and (sample_range is None or sample_range[0] <= i <= sample_range[1])
            if not fresh and meta.exists() and png.exists() and png.stat().st_size>0:
                entry=json.loads(meta.read_text())
            else:
                anchors,balances=render_sample(tl,key,unit,png)
                entry=dict(u=unit,file=png.name,anchors=anchors,balances=balances)
                meta.write_text(json.dumps(entry),encoding="utf-8")
            entries.append(entry)
        index=dest/"index.json"
        index.write_text(json.dumps(dict(samples=entries,size=entries[0]["anchors"]["size"])),encoding="utf-8")
        print("READY "+key,flush=True)


if __name__=="__main__":
    main()
