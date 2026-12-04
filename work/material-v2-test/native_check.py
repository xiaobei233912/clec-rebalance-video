from pathlib import Path
import runpy,json
env=runpy.run_path(str(Path('scene/style_v2.py').resolve()))
fn=env['render']
out=Path('work/material-v2-test/native').resolve()
out.mkdir(exist_ok=True)
fn.__globals__['OUT']=out
panel=json.loads(Path('timeline.json').read_text(encoding='utf-8'))['style_frames_v2']['01']['panels'][0]
fn('01',panel,False)
