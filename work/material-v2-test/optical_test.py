from pathlib import Path
import runpy
root=Path.cwd()
p=root/'scene/style_frames.py'
old={"__file__":str(p)}
exec(compile(p.read_text(encoding='utf-8').split('\npanels = {}')[0],str(p),'exec'),old)
m=runpy.run_path(str(root/'scene/material_v2.py'))
old.update({k:m[k] for k in ('BOTTOM','DATUM','RIM','RAD','SCALE')})
old['OUTPUT']=root/'work/material-v2-test'
import bpy
def custom(asset,x,y,panel,frame,sch):
    if asset=='QQQ':
        for o in list(bpy.context.scene.objects):
            if o.type=='LIGHT': bpy.data.objects.remove(o,do_unlink=True)
        m['setup_lights'](bpy.context.scene)
    m['build_tank'](asset,x,y,panel,frame)
old['tank']=custom
old['render']('01',old['DATA']['style_frames']['01']['panels'][0],320,100)

