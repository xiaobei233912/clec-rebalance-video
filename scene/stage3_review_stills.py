"""Fresh high-sample stills with the material and pipe rig used in the revised film.

blender -b -P scene/stage3_review_stills.py -- YYYYMMDD-HHMMSS [02 05d ...]
"""
import json
import runpy
import sys
from pathlib import Path
from datetime import datetime

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import phase3_rig as stills
import phase3r2_rig as revised
import summary_cash_optics


def calibrated_tank(asset, x, y, panel, frame):
    summary_cash_optics.build_tank(asset, x, y, panel, frame)
    if (asset, frame) != ('QQQ', '02'):
        return
    tranche = next(o for o in bpy.context.scene.objects if o.name.startswith('QQQ | tranche | resin volume'))
    nodes = tranche.data.materials[0].node_tree.nodes
    wet = next(n for n in nodes if n.type == 'EMISSION')
    exposure = wet.inputs['Strength'].links[0].from_node
    # The 100 mm high-sample still has a different optical path from the
    # preview. Calibrate the direct-view surface response after AgX.
    exposure.inputs[1].default_value = .506


def main():
    stamp, *requested = sys.argv[sys.argv.index('--') + 1:]
    seed = int(datetime.strptime(stamp, '%Y%m%d-%H%M%S').timestamp()) % 100003
    dest = ROOT / 'work/stage3-r3' / stamp / 'plates'
    dest.mkdir(parents=True, exist_ok=True)
    stills.OUT = dest
    stills.build_tank = calibrated_tank
    stills.sleeve_material = revised.sleeve_material
    stills.route = revised.route
    original_camera = stills.camera

    def studio_camera(scene, name, width, height):
        scene.cycles.seed = seed
        return original_camera(scene, name, width, height)

    stills.camera = studio_camera
    data = json.loads((ROOT / 'timeline.json').read_text(encoding='utf-8-sig'))
    audited = runpy.run_path(str(ROOT / 'numbers.py'))['timeline']()
    assert data['style_frames_v2'] == audited['style_frames_v2']
    panels = {key if len(row['panels']) == 1 else key + chr(97+i): panel
              for key, row in data['style_frames_v2'].items()
              for i, panel in enumerate(row['panels'])}
    for key in requested or panels:
        file = dest / (key + '.png')
        panel = panels[key]
        stills.render(key, panel, False)
        sc = bpy.context.scene
        meta = file.with_suffix('.json')
        anchors = json.loads(meta.read_text(encoding='utf-8'))
        anchors['render'] = {'batch': stamp, 'blender': bpy.app.version_string,
                             'samples': sc.cycles.samples, 'seed': seed,
                             'device': sc.cycles.device, 'denoiser': sc.cycles.denoiser,
                             'fresh_quartz_meshes': sum(obj.name.startswith('Open quartz bore') for obj in sc.objects)}
        assert anchors['render']['fresh_quartz_meshes'] == len(anchors['routes'])
        if key == '05d':
            x, y = 2.15, 0
            def position(amt, x_offset=0, y_offset=-revised.RAD):
                p = Vector((x+x_offset, y+y_offset, summary_cash_optics.height(amt)))
                uv = world_to_camera_view(sc, sc.camera, p)
                return [round(uv.x * sc.render.resolution_x, 3), round((1-uv.y) * sc.render.resolution_y, 3)]
            cash = anchors['vessels']['cash']
            cash['h_front'] = position(panel['h'])
            cash['level'] = cash['liquid_front'] = position(panel['balances']['cash'])
            cash['h'] = position(panel['h'], revised.RAD, 0)
            cash['level_right'] = position(panel['balances']['cash'], revised.RAD, 0)
            cash['full_scale'] = summary_cash_optics.FULL_SCALE
        meta.write_text(json.dumps(anchors, indent=2, ensure_ascii=False), encoding='utf-8')
        print('NEW STILL:', key, file, flush=True)


if __name__ == '__main__':
    main()
