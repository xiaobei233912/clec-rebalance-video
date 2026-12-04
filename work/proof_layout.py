import runpy,json
from pathlib import Path
from PIL import Image
ns=runpy.run_path("overlay/style_frames.py")
layers=ns["layers"]; g=layers.__globals__
actual=g["PLATES"]; w=g["WORK"]; g["WORK"]=w/"proof-review"; g["PLATES"]=g["WORK"]/"plates"; g["PLATES"].mkdir(exist_ok=True,parents=True)
d=json.load(open("timeline.json",encoding="utf-8"))
for k in ("01","02","03"):
 a=json.loads((actual/(k+".json")).read_text())
 (g["PLATES"]/(k+".json")).write_text(json.dumps(a))
 Image.open(actual/(k+"-proof.png")).resize(tuple(a["size"]),Image.Resampling.LANCZOS).save(g["PLATES"]/(k+".png"))
 layers(k,d)
sheet=Image.new("RGB",(1080,640))
for i,k in enumerate(("01","02","03")):
 sheet.paste(Image.open(g["WORK"]/"preview"/(k+".png")).resize((360,640),Image.Resampling.LANCZOS),(360*i,0))
sheet.save(g["WORK"]/"contact.png")
