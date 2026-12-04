"""Thin quartz transfer lines and optically separate, source-coloured liquid cores."""
import math
import bpy
from mathutils import Vector
from phase3_rig import (BOTTOM, DATUM, RAD, RIM, SCALE, BORE, SLEEVE,
                        DOSE_RADIUS, DOSE_HALF_LENGTH, PALETTE, rgb, finish,
                        dose_material, cord, valve, camera, compose,
                        silhouette_mask, cyclorama)
from phase3r2_material import build_tank, setup_lights, strict_emission


def sleeve_material():
    mat = bpy.data.materials.new("Thin quartz: straight transmission, optical refraction")
    mat.use_nodes = True
    n, link = mat.node_tree.nodes, mat.node_tree.links.new
    n.remove(n["Principled BSDF"])
    clear = n.new("ShaderNodeBsdfTransparent")
    glass = n.new("ShaderNodeBsdfGlass")
    glass.inputs["IOR"].default_value = 1.46
    glass.inputs["Roughness"].default_value = .035
    coat = n.new("ShaderNodeMixShader")
    coat.inputs[0].default_value = .07
    link(clear.outputs[0], coat.inputs[1])
    link(glass.outputs[0], coat.inputs[2])
    link(coat.outputs[0], n["Material Output"].inputs["Surface"])
    return mat


def flow_material(src, start_x, end_x, phase, mini):
    mat = bpy.data.materials.new("Transmissive flow with a luminous downstream crest: "+src)
    mat.use_nodes = True
    n, link = mat.node_tree.nodes, mat.node_tree.links.new
    n.remove(n["Principled BSDF"])
    geo, separate = n.new("ShaderNodeNewGeometry"), n.new("ShaderNodeSeparateXYZ")
    link(geo.outputs['Position'], separate.inputs[0])
    t = n.new('ShaderNodeMath')
    t.operation = 'MULTIPLY_ADD'
    t.inputs[1].default_value = 1 / (end_x-start_x)
    t.inputs[2].default_value = -start_x/(end_x-start_x)
    link(separate.outputs['X'], t.inputs[0])

    # A persistent graded tail communicates the allowed direction when paused.
    # A brighter narrow crest then advances independently during an actual flow.
    shape = n.new('ShaderNodeValToRGB')
    shape.color_ramp.interpolation = 'EASE'
    elements = shape.color_ramp.elements
    vals = [(0.,.035),(.25,.07),(.52,.18),(.79,.65),(.94,1.),(1.,.9)]
    for i,(pos, val) in enumerate(vals):
        el = elements[0] if i==0 else elements[-1] if i==len(vals)-1 else elements.new(pos)
        el.position = pos
        el.color = (val,val,val,1.)
    link(t.outputs[0],shape.inputs[0])
    difference = n.new('ShaderNodeMath')
    difference.operation='SUBTRACT'
    difference.inputs[1].default_value=phase
    link(t.outputs[0],difference.inputs[0])
    absolute = n.new('ShaderNodeMath')
    absolute.operation='ABSOLUTE'
    link(difference.outputs[0],absolute.inputs[0])
    crest=n.new('ShaderNodeMath')
    crest.operation='MULTIPLY_ADD'
    crest.use_clamp=True
    crest.inputs[1].default_value=-6.
    crest.inputs[2].default_value=1.
    link(absolute.outputs[0],crest.inputs[0])
    gain=n.new('ShaderNodeMath')
    gain.operation='MULTIPLY_ADD'
    gain.inputs[1].default_value=.19 if mini else .85
    link(crest.outputs[0],gain.inputs[0])
    link(shape.outputs['Color'],gain.inputs[2])
    strength=n.new('ShaderNodeMath')
    strength.operation='MULTIPLY'
    strength.inputs[1].default_value=26. if mini else 15.
    link(gain.outputs[0], strength.inputs[0])
    volume=n.new('ShaderNodeVolumePrincipled')
    volume.inputs['Density'].default_value=.02
    volume.inputs['Color'].default_value=(*rgb(src),1)
    volume.inputs['Emission Color'].default_value=(*rgb(src),1)
    link(strength.outputs[0],volume.inputs['Emission Strength'])
    link(volume.outputs[0],n['Material Output'].inputs['Volume'])
    link(n.new('ShaderNodeBsdfTransparent').outputs[0],n['Material Output'].inputs['Surface'])
    return mat


def route(panel, src, dst, pos, mats, capsule=False, miniature=False, offset=0,
          phase=.83, growth=1., flow_pos=.5):
    x1,y1=pos[src]
    x2,y2=pos[dst]
    sign=1 if x2>x1 else -1
    # In the four-up frame the dual paths must stay separated all the way
    # through both ports. Both channels remain under the real liquid surface.
    port_delta = (offset - .24) if miniature and offset else -.095
    pickup=DATUM+SCALE*panel['balances'][src]
    z1=pickup + port_delta
    z2=DATUM+SCALE*panel['balances'][dst]+port_delta
    surplus = panel['method']==1 and src=='QQQ' and panel['before']['QQQ']>panel['after']['QQQ']
    thickness=SCALE*max(0.,panel['balances'][src]-panel['after'].get(src,panel['balances'][src]))
    if surplus:
        z1=pickup - thickness*.43
    # Distribute the two summary pipes over a readable length without widening
    # the instrument group. The transparent ports sit on the front-side wall.
    port_x=.47 if miniature else RAD-.052
    port_y=-math.sqrt(max(.0001,RAD**2-port_x**2))
    a=Vector((x1+sign*port_x, y1+port_y, z1))
    b=Vector((x2-sign*port_x, y2+port_y, z2))
    def path(t):
        k=t*t*(3-2*t)
        return Vector((a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t-.04*math.sin(math.pi*t)**2,a.z+(b.z-a.z)*k))
    bore = .119 if miniature else BORE
    outer = bore + (.012 if miniature else .014)
    view=Vector((0,-1,.19)).normalized()
    def basis(t):
        tang=(path(min(1.,t+.001))-path(max(0.,t-.001))).normalized()
        normal=tang.cross(view).normalized()
        forward=normal.cross(tang).normalized()
        return normal,forward
    def aperture(t):
        if not surplus: return 1.
        v=min(1.,t/.16)
        start=max(.035,min(1.,.43*thickness/outer))
        return start+(1-start)*v*v*(3-2*v)
    def at(t,r,angle):
        normal,front=basis(t)
        return path(t)+normal*(r*math.cos(angle)*aperture(t))+front*(r*math.sin(angle))
    def sweep(name, radii, material, upto):
        verts,faces=[],[]
        count=36
        sections=[(t*upto,i) for t,i in radii]
        for t,r in sections:
            normal,front=basis(t)
            center=path(t)
            for j in range(count):
                an=math.tau*j/count
                verts.append(tuple(center+normal*(r*math.cos(an)*aperture(t))+front*(r*math.sin(an))))
        for i in range(len(sections)):
            ni=(i+1)%len(sections)
            for j in range(count):
                nj=(j+1)%count
                faces.append((i*count+j,ni*count+j,ni*count+nj,i*count+nj))
        mesh=bpy.data.meshes.new(name); mesh.from_pydata(verts,[],faces); mesh.update()
        obj=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(obj)
        mesh.materials.append(material)
        for poly in mesh.polygons: poly.use_smooth=True
        return obj
    n=60
    along=[i/n for i in range(n+1)]
    length=max(.002,min(1.,growth))
    sweep('Open quartz bore',[(t,outer) for t in along]+[(t,bore) for t in reversed(along)],mats['sleeve'],length)
    # Narrow softbox images travel down the curved glass exterior, parallel to
    # a distinct, narrower liquid core. Their camera-side gap stays transparent.
    keyline=strict_emission('Long softbox mirror image','paper',.83)
    rimline=strict_emission('Lower strip mirror image','cash',.34)
    for angle,mat,width in [(math.radians(15),keyline,.0068),(math.radians(155),rimline,.0058)]:
        cord('Surface reflection', [at(t*length,outer,angle) for t in along],
             width*(1.18 if miniature else 1),mat)
    # Polished narrow rim on each wall port; its centre stays optically open.
    for t in (0.,length):
        cord('Coupler polished edge',[at(t,outer+.004,math.tau*j/52) for j in range(53)],
             .010 if miniature else .012,rimline)
    mode=panel.get('_animation_phase','')
    flow=1.
    if mode=='grow':flow=0.
    elif mode=='transfer':flow=min(1.,flow_pos/.16)
    if flow>.001:
        # A narrow soft resin column, with the same optical transparency as
        # the exposed reservoir. The miniature tip swells slightly downstream.
        def core(t):
            radius=bore*(.40 if capsule else .48)
            return radius*(.60+.73*t**1.6) if miniature else radius
        end=min(length,flow)
        sweep(src+' fluid in bore',[(t,core(t*end)) for t in along]+[(1.,.0001),(0.,.0001)],
              flow_material(src,a.x,b.x,phase,miniature),end)
    t=max(.002,min(length-.002,flow_pos,.995))
    bead=path(t)
    if capsule:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,location=bead)
        ob=bpy.context.object;ob.name='Fixed D at 90 percent bore'
        ob.scale=(DOSE_RADIUS,DOSE_RADIUS,DOSE_HALF_LENGTH)
        ob.rotation_euler=(path(min(1.,t+.003))-path(max(0.,t-.003))).normalized().to_track_quat('Z','Y').to_euler()
        ob.data.materials.append(mats['dose']);ob.pass_index=2
        for poly in ob.data.polygons:poly.use_smooth=True
    return bead,path(.3),path(.7)
