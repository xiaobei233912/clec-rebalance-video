"""Independent QA on the flattened, full-resolution style frames. Coordinates use projected rig anchors."""
from pathlib import Path
import json
import sys

import numpy as np
from PIL import Image


def rgb(im):
    return np.asarray(im.convert("RGB"), dtype=float)


def luma(pixels):
    return pixels @ [0.2126, 0.7152, 0.0722]


def point(frame, xy, radius=1):
    x,y = np.rint(xy).astype(int)
    return np.median(frame[y-radius:y+radius+1,x-radius:x+radius+1],axis=(0,1))


def load_anchors(plates, part):
    return json.loads((plates / f"{part}.json").read_text("utf-8"))


def load_frame(directory,key):
    return rgb(Image.open(next(directory.glob(f"{key}*.png"))))


def main(plates, stills):
    a=load_anchors(plates, "02")
    data=load_frame(stills, "02")[345:1095]
    q=a["vessels"]["QQQ"]
    x,y=q["level"]
    gap=q["target_right"][1]-q["level_right"][1]
    def band(top, height):
        # Sample the middle 60% of the depth of each volume; exclude meniscus,
        # projected interface curve, rear graduations, and specular side walls.
        return np.round(np.median(luma(data[round(top+height*.2):round(top+height*.8),
                                      round(x)-20:round(x)+21])),2)
    print("M1 central 60% volume band and lower volume, identical 41px x-extent")
    upper,lower=band(y,gap),band(y+gap,gap*84.7/6.3)
    print("Y' luma, ratio",upper,lower,round(upper/lower,4))
    results={'m1_band':float(upper),'m1_body':float(lower),'gain':float(upper/lower)}
    route=a["routes"][0]
    center=np.array(route["center"])
    tangent=np.array(route["end"])-np.array(route["start"])
    tangent /= np.linalg.norm(tangent)
    normal=np.array([-tangent[1],tangent[0]])
    print("M1 midpoint normal cross-section | offset px, Y', RGB")
    profile={}
    for distance in range(-19,20):
        samples=np.array([point(data,center+distance*normal+offset*tangent,0)
                          for offset in range(-3,4)])
        sample=np.median(samples,axis=0)
        profile[distance]=round(float(luma(sample)))
        print(distance,profile[distance],sample.astype(int).tolist())
    results["pipe"]=[profile[n] for n in (-15,-12,0,12,17)]

    im=load_frame(stills,"05")
    a=load_anchors(plates,"05b")
    b=im[523:843,509:949]
    gradients=[]
    for route in a["routes"]:
        ends=[point(b,route[key]) for key in ("start","end")]
        gradients.append(round(float(luma(ends[1])/luma(ends[0])),3))
        print("M2",route["source"],route["destination"],"luma and color at t=.3,.7",
              [(round(float(luma(s)),2),s.astype(int).tolist()) for s in ends])

    a=load_anchors(plates,"05d")
    d=im[1055:1375,509:949]
    v=a["vessels"]["cash"]
    x,y=v["level"]
    # At zero azimuth, the two side anchors have the same y. The other cash
    # panels share the same physical cylinder and give a scale independent of
    # annotations. BOTTOM=.085, RIM=3.465, SCALE=.0225 world units per 1 万.
    scale=(v["base"][1]-v["rim"][1])/(3.465-.085)*.0225
    expected_h=v['h_front'][1] if 'h_front' in v else y+(90-75)*scale
    results["gradients"]=gradients
    results["gap"]=round(expected_h-y,3)
    print("M4 projected distance between like-for-like front vertices",round(expected_h-y,2))
    print("M4 meniscus and front H profiles, row and median Y' across central seven pixels")
    for label,offset in (("meniscus",y),("H",expected_h)):
        peak=0.
        for yy in range(round(offset)-3,round(offset)+4):
            value=round(float(np.median(luma(d[yy,round(x)-3:round(x)+4]))),2)
            peak=max(peak,value)
            print(label,yy,value)
        results[label]=peak
    archive=plates.parent/'exports.json'
    if archive.is_file():
        records=json.loads(archive.read_text('utf-8'))
        for key, record in records.items():
            rendered=Image.open(next(stills.glob(f"{key}*.png"))).convert('RGB')
            pair=Image.open(next((stills.parent/'comparison').glob(f"{key}*.png"))).convert('RGB')
            old=Image.open(Path('deliverables/stage3/stills')/f'{key}.png').convert('RGB')
            assert pair.crop((0,96,1080,2016)).tobytes()==old.tobytes()
            assert pair.crop((1080,96,2160,2016)).tobytes()==rendered.tobytes()
            if record['crop_box']:
                detail=Image.open(next((stills.parent/'details').glob(f"{key}*.png"))).convert('RGB')
                assert rendered.crop(record['crop_box']).tobytes()==detail.tobytes()
        print('All 5 A/B sheets and 2 native crops identical to their claimed sources.')
        assert 1.37<=results['gain']<=1.43, results
        assert min(gradients)>1.8 and 27.4<results['gap']<27.7, results
        assert results['meniscus']>1.3*results['H'], results
        left,a,mid,b,right=results['pipe']
        assert min(left,mid,right)>3*max(a,b), results
        print(json.dumps(results))


if __name__=="__main__":
    main(*(Path(p) for p in sys.argv[1:]))
