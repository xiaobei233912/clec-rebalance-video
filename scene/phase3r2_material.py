"""Optical corrections for the second animatic, layered on the approved instruments."""
import bpy
from phase3_material import (BOTTOM, DATUM, RIM, RAD, SCALE, WET_RADIUS,
                             arc, enamel, material, rgb, setup_lights)
from phase3_material import build_tank as build_approved_tank


def strict_emission(name, key, strength):
    mat, nodes, links, out = material(name)
    emitter = nodes.new('ShaderNodeEmission')
    emitter.inputs['Color'].default_value = rgb(key)
    emitter.inputs['Strength'].default_value = strength
    links.new(emitter.outputs[0], out.inputs['Surface'])
    return mat


def boost_surplus(obj):
    mat = obj.data.materials[0]
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    out = nodes['Material Output']
    existing = out.inputs['Surface'].links[0].from_socket
    # Under AgX the shallow upper volume alone loses brightness with optical
    # path length. Carry the remainder as a view-only transparent interface
    # response so the band stays bright even as the picked-up layer thins.
    view = nodes.new('ShaderNodeLightPath')
    exposure = nodes.new('ShaderNodeMath')
    exposure.operation = 'MULTIPLY'
    exposure.inputs[1].default_value = .147
    links.new(view.outputs['Is Camera Ray'], exposure.inputs[0])
    wet = nodes.new('ShaderNodeEmission')
    wet.inputs['Color'].default_value = rgb('QQQ')
    links.new(exposure.outputs[0], wet.inputs['Strength'])
    combined = nodes.new('ShaderNodeAddShader')
    links.new(existing, combined.inputs[0])
    links.new(wet.outputs[0], combined.inputs[1])
    links.new(combined.outputs[0], out.inputs['Surface'])


def build_tank(asset, x, y, panel, frame_id):
    before = set(bpy.context.scene.objects)
    build_approved_tank(asset, x, y, panel, frame_id)
    made = set(bpy.context.scene.objects)-before
    if asset == 'QQQ' and panel['method'] == 1:
        for ob in made:
            if 'tranche | resin volume' in ob.name:
                boost_surplus(ob)
            if ob.name.startswith('QQQ | target') and ob.type == 'CURVE':
                ob.data.bevel_depth = .0045
                ob.data.materials[0] = strict_emission('Fine target on the outside face', 'QQQ', .57)
    if asset == 'cash' and frame_id == '05d':
        level = DATUM+SCALE*panel['balances'][asset]
        datum = DATUM+SCALE*panel['h']
        for ob in made:
            if 'reserve H ring' in ob.name:
                bpy.data.objects.remove(ob, do_unlink=True)
        # Front and rear halves occupy the exact same reference plane. The rear
        # half is seen through the mint medium. Avoid giving it the brightness
        # of an exposed meniscus, which visually raised H into the real surface.
        front = strict_emission('H, front satin metal', 'cash', .32)
        underside = strict_emission('H, shadow at contact', 'mute', .042)
        rear = strict_emission('H, back through resin', 'mute', .024)
        arc('cash | H machined groove', x,y,RAD+.010,datum-.01,-180,0,.025,underside)
        arc('cash | H front', x,y,RAD+.019,datum,-180,0,.016,front)
        arc('cash | H rear', x,y,RAD+.014,datum,0,180,.006,rear)
        keylight = strict_emission('Cash meniscus reflection', 'cash', 1.18)
        arc('cash | meniscus contact', x,y,WET_RADIUS-.002,level+.014,
            -172,-8,.014,keylight)
