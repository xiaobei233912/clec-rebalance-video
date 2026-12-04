"""Render the closing cash gauge using the same calibrated tank as still 05d."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import animatic
import phase3r2_material as optics
import phase3r2_rig as rig
import summary_cash_optics as gauge


def height(asset, amount):
    return gauge.height(amount) if asset == 'cash' else optics.DATUM + optics.SCALE * amount


def main():
    animatic.OUT = HERE.parent / 'work/stage3-r3/anim'
    animatic.rig = rig
    animatic.optics = optics
    rig.build_tank = gauge.build_tank
    original_state = animatic.state
    original_render = animatic.render_sample

    def summary_state(timeline, key, u):
        assert key == 'summary4'
        panel, camera, phase = original_state(timeline, key, u)
        panel['_animation_phase'] = phase
        panel['_animation_u'] = u
        return panel, camera, phase

    def summary_render(timeline, key, u, filepath):
        anchors, balances = original_render(timeline, key, u, filepath, level_height=height)
        cash = anchors['vessels']['cash']
        # The orthographic camera gives the front face and side face the same
        # projected separation between the reference ring and free surface.
        cash['h_front'] = [round(level + ring - side, 3) for level, ring, side in
                           zip(cash['level'], cash['h'], cash['level_right'])]
        cash['full_scale'] = gauge.FULL_SCALE
        return anchors, balances

    animatic.state = summary_state
    animatic.render_sample = summary_render
    if '--' not in sys.argv:
        sys.argv.extend(['--', 'summary4'])
    animatic.main()


if __name__ == '__main__':
    main()
