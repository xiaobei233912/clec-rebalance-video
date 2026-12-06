"""Decode and inspect the delivered 1080 × 1920 film. See --help for optional paths."""
import argparse
import csv
import json
import re
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "overlay"))
from movie import Movie, SIZE
from build_animatic import ATLAS, OUT, FILM_NAME, SCALE, Atlas


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def command(args, check=True):
    proc = subprocess.run([str(s) for s in args], capture_output=True)
    if check and proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[-3000:])
    return proc


def inspect_streams(ff, path, movie, require_chapters):
    meta = command([ff,"-hide_banner","-i",path],check=False).stderr.decode("utf-8","replace")
    v = next((s.strip() for s in meta.splitlines() if ": Video:" in s), "")
    a = next((s.strip() for s in meta.splitlines() if ": Audio:" in s), "")
    require("h264" in v and re.search(r"\b1080x1920\b",v) and re.search(r"\b30(?:\.0+)? fps\b",v), v)
    require("yuv420p" in v, "Expected 4:2:0 preview video")
    require("aac" in a and "stereo" in a and "48000 Hz" in a, "Expected the stereo AAC music track at 48 kHz")
    timestamp_pairs = re.findall(r"Chapter #\d+:\d+: start ([\d.]+), end ([\d.]+)",meta)
    fps=movie.film["fps"]
    expected=list(zip(movie.film["chapter_starts"],movie.film["chapter_starts"][1:]))
    if require_chapters or timestamp_pairs:
        require(len(timestamp_pairs)==len(expected)==7,"Expected seven encoded chapters")
        for (s,e),(want_s,want_e) in zip(timestamp_pairs,expected):
            require(abs(float(s)*fps-want_s)<=1 and abs(float(e)*fps-want_e)<=1, f"Chapter bounds {s}, {e}")
    return dict(video=v,audio=a,chapters=timestamp_pairs)


def cue_frame(cue, fraction):
    return cue["start"]+round((cue["end"]-cue["start"]-1)*fraction)


def decode(ff,path,selected,temp,total_frames):
    # Keep FFmpeg's expression tree shallow when checking many distinct frames.
    groups = ["(" + "+".join(f"eq(n,{f})" for f in selected[i:i+12]) + ")"
              for i in range(0, len(selected), 12)]
    filt = "select='" + "+".join(groups) + "'"
    # The first output counts every decoded video frame. The second writes only
    # requested original frames at native resolution, with no seek rounding.
    args=[ff,"-hide_banner","-v","error","-nostdin","-nostats","-progress","pipe:1","-i",path,
          "-map","0:v:0","-map","0:a:0","-fps_mode","passthrough","-f","null","-",
          "-map","0:v:0","-vf",filt,"-fps_mode","passthrough","-threads","2",
          "-start_number","0",temp/"%04d.png"]
    proc=command(args)
    counts=re.findall(rb"(?:^|\n)frame=(\d+)",proc.stdout)
    require(counts and int(counts[-1])==total_frames,
            f"Expected {total_frames} frames; decode ended {counts[-1:]}")
    images=sorted(temp.glob("*.png"))
    require(len(images)==len(selected), "Some requested frames were not decoded")
    return dict(zip(selected,images))


def read_frame(paths,frame):
    with Image.open(paths[frame]) as im:
        require(im.size==SIZE,"Unexpected decoded dimensions")
        return im.convert("RGB")


def verify_subtitles(movie,paths):
    rows=[]
    for cue in movie.cues:
        if cue["id"]=="drop":continue
        f=cue_frame(cue,.5)
        im=np.asarray(read_frame(paths,f),dtype=np.float32)
        ref=np.asarray(movie.copy_layer(cue["id"]),dtype=np.float32)
        # Compare the ink itself. Fully opaque interiors are independent of
        # the underlying scene, so moving/occluded 3D does not affect this check.
        mask=ref[:,:,3]>247
        require(mask.sum()>20, f"No caption ink in {cue['id']}")
        err=np.abs(ref[:,:,:3][mask]-im[mask]).max(axis=1)
        rate=float((err<=42).mean())
        rows.append(dict(cue=cue["id"],frame=f,ink_pixels=int(mask.sum()),
                         match_within_42=round(rate,5),median_rgb_error=round(float(np.median(err)),2)))
        require(rate>=.83,f"Caption mismatch: {cue['id']} at frame {f}, match {rate:.2%}")
    return rows


def verify_reveals(movie, paths):
    """At encoded frames either side of each second reveal, sample its glyph interiors."""
    checks=[]
    for c in movie.cues:
        delay=c["reveal_delay_frames"]
        if not delay:
            continue
        reference=Image.new("RGBA",SIZE)
        formula=movie.formula_layer(c["id"])
        verdict=None if c["retained_verdicts"] else movie.verdict_layer(c["id"])
        for layer in (formula,verdict):
            if layer is not None:
                reference.alpha_composite(layer)
        ref=np.asarray(reference,dtype=np.int16)
        mask=ref[:,:,3]>247
        require(mask.sum()>10, f"No delayed ink for {c['id']}")
        base=c["start"]+delay
        rates=[]
        for f in (base-1,base+movie.film["fade_frames"]+1):
            image=np.asarray(read_frame(paths,f),dtype=np.int16)
            error=np.max(np.abs(image[mask]-ref[:,:,:3][mask]),axis=1)
            rates.append(float(np.mean(error<=42)))
        require(rates[0]<.12 and rates[1]>.83, f"Encoded reveal mismatch {c['id']}: {rates}")
        checks.append({"id":c["id"],"delay":delay,"ink_match_before_after":rates})
    return checks


def verify_annotations(movie, paths, keys=("ratio_up_target", "ratio_down_target", "smart_profit",
                                          "defense_flow", "active_flow", "summary")):
    atlas = Atlas(ATLAS)
    results = {}
    for key in keys:
        cue = movie.byid[key]
        frame = cue_frame(cue, .5)
        image = np.asarray(read_frame(paths, frame), dtype=np.int16)
        panels = movie.state(frame)["panels"]
        if key == "summary":
            panels = [panels[-1]]
        for panel in panels:
            plate = Image.new("RGBA", SIZE)
            geometry = atlas.geometry(panel["key"], panel["progress"])
            movie.annotate(plate, panel, geometry, cue)
            ref = np.asarray(plate, dtype=np.int16)
            # Count the bright type/leader ink only, excluding dark badge backgrounds.
            mask = (ref[:,:,3] > 245) & (ref[:,:,:3].mean(2) > 115)
            err = np.max(np.abs(image[mask]-ref[:,:,:3][mask]), axis=1)
            rate = float(np.mean(err<52)) if len(err) else 0
            require(len(err)>25 and rate>.8, f"Missing projected ink: {key}/{panel['key']} ({rate:.2%})")
            results[f"{key}/{panel['key']}"] = round(rate, 4)
    return results


def inspect_visible_onsets(movie, paths):
    observations = []
    for event in movie.film['events']:
        cue = movie.byid[event['cue']]
        kind = event['kind']
        if cue['id'] == 'drop' or kind in ('管内流动', '转场'):
            continue
        title = (movie.verdict_layer(cue['id']) if kind == '判断揭晓' else movie.body_layer(cue['id']))
        ref = np.asarray(title, dtype=np.float32)
        frame = event['frame']
        before = np.asarray(read_frame(paths, frame-1), dtype=np.float32)
        # Ignore coincident ink from the preceding caption. Compare newly lit
        # glyph interiors against the local backdrop on the encoded video.
        for i in range(frame, frame+3):
            dy, _ = movie.poses(i, cue)['verdict' if kind == '判断揭晓' else 'body']
            reference = np.roll(ref, dy, axis=0)
            mask = (reference[:,:,3]>247) & (reference[:,:,:3].mean(2) - before.mean(2) > 80)
            require(mask.sum()>12, f'No isolated onset pixels for {cue["id"]}')
            after = np.asarray(read_frame(paths, i), dtype=np.float32)
            change = np.mean(after[mask]-before[mask], axis=1)
            if np.median(change)>2:
                observed_offset = i - event['beat_time']*movie.film['fps']
                require(abs(observed_offset)<=3, f'Decoded text onset exceeds beat tolerance: {cue["id"]}')
                observations.append(dict(cue=cue['id'], kind=kind, first_visible_frame=i,
                                         measured_offset=round(observed_offset,4)))
                break
        else:
            raise ValueError(f'No encoded caption onset near measured beat for {cue["id"]}')
    return observations


def inspect_cards(movie, paths, cards):
    """Prove the black field around the actual glyphs, including the first and last blank frames."""
    rows = {}
    for frame, cue in cards.items():
        image = np.asarray(read_frame(paths, frame)).max(axis=2)
        if frame in (cue["start"], cue["end"]-1):
            outside_peak = int(image.max())
        else:
            alpha = movie.copy_layer(cue["id"]).getchannel("A")
            box = alpha.getbbox()
            require(box and abs((box[0]+box[2])/2-SIZE[0]/2)<3*SCALE, f"Card alignment: {cue['id']}")
            # H.264 transform blocks introduce slight ringing next to white lettering.
            # Keep that allowance local to the glyphs, including gaps between title lines.
            allowed = cv2.dilate(np.asarray(alpha), np.ones((33,33),np.uint8))
            outside_peak = int(image[allowed==0].max())
        require(outside_peak<=5, f"Visible objects outside title at frame {frame}: {outside_peak}")
        rows[str(frame)] = {"cue":cue["id"], "background_peak_rgb":outside_peak}
    return rows


def inspect_opening(movie, paths):
    expected = movie.film["opening_action_frame"]
    for frame in range(expected+1):
        image = np.asarray(read_frame(paths, frame)).max(axis=2)
        if np.count_nonzero(image>5)>30:
            require(frame == expected, f"Opening appeared on frame {frame}, expected {expected}")
            return frame
    raise ValueError(f"Opening missing at expected frame {expected}")


def read_hold_table(movie, path):
    with path.open(encoding="utf-8-sig",newline="") as src:
        rows=list(csv.DictReader(src))
    expected=[c["id"] for c in movie.cues if c["id"]!="drop"]
    require(expected==[r["字幕编号"] for r in rows],"Missing or repeated audited cue")
    for row in rows:
        cue=movie.byid[row["字幕编号"]]
        index=movie.cues.index(cue)
        prev=movie.cues[index-1] if index else None
        judgments=cue.get("verdicts",[])
        retained=bool(judgments and prev and prev.get("verdicts")==judgments)
        require(retained==cue["retained_verdicts"],f"Retention mismatch: {cue['id']}")
        parts=[text for _,text in movie.audit_content(cue)]
        expected_text="".join("".join(parts).split())
        require(expected_text=="".join(row["同屏新增文字"].split()),f"Combined text mismatch: {cue['id']}")
        count=len("".join(row["同屏新增文字"].split()))
        detail=bool(cue["formula"] or (judgments and not retained))
        speed=.16 if cue["layout"]=="card" else .30
        minimum=max(3.,count*speed + 1.2*detail, 6. if cue["layout"] in ("split","grid") else 0.)
        require(count==int(row["同屏新字数"]) and abs(minimum-float(row["合并所需秒"]))<.001,
                f"Wrong merged count: {cue['id']}")
        effective=float(row["有效合并停留秒"])
        require(effective+.0005>=minimum and row["结果"]=="通过",f"Unreadable hold for {cue['id']}")
        full=cue["start"]+cue["reveal_delay_frames"]+movie.film["fade_frames"]
        last=cue["end"]-cue["exit_frames"]
        require(int(row["最迟完全显现帧"])==full and int(row["有效阅读截止帧（不含）"])==last,
                f"Reading interval differs from actual fade: {cue['id']}")
        require(abs((last-full)/movie.film["fps"]-effective)<.00051,"CSV hold arithmetic")
    return dict(rows=len(rows),all_passed=True)


def verify_music_events(movie, path):
    analysis = json.loads((ROOT/"assets/music/analysis.json").read_text(encoding="utf-8"))
    analysis = runpy.run_path(str(ROOT/"score_loop.py"))["extend_score"](analysis, movie.film["music"]["repeat_count"])
    beats = analysis["beat_times"]
    sections = analysis["section_times"]
    require(len(beats)>200 and all(a<b for a,b in zip(beats,beats[1:])), "Invalid beat measurements")
    require(len(sections)>2, "Missing detected structural boundaries")
    with path.open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    fps = movie.film["fps"]
    expected = movie.film["events"]
    require(len(rows)==len(expected), "Events and timing rows differ")
    errors = []
    for row, event in zip(rows, expected):
        f = event["frame"]
        t = beats[event["beat_index"]-1]
        offset = f - t*fps
        require(abs(event["beat_time"]-t)<.00001 and abs(event["offset_frames"]-offset)<.002,
                "Event drift from the measured audio")
        require((row["字幕编号"],row["事件"],int(row["对齐后事件帧"])) == (event["cue"],event["kind"],f),
                "Event CSV does not match the edit")
        require(abs(float(row["音乐实测节拍时间（秒）"])-t)<.0001 and
                abs(float(row["偏移帧数（画面减音乐）"])-offset)<.002 and abs(offset)<=3,
                "Measured offset exceeds the review tolerance")
        require(abs(fps * min(abs(b-f/fps) for b in beats) - abs(offset))<.01,
                "Reported music beat was not the nearest detected beat")
        errors.append(offset)
    for key in ("recall_up","recall_down"):
        require(any(e["kind"]=="回顾卡入点" and e["cue"]==key and e["frame"]==movie.byid[key]["start"]+1
                    for e in expected), "Missing recap entry")
    return {"events":len(rows),"sections":sections,"max_absolute_frames":max(map(abs,errors))}


def motion(movie,paths,flows):
    results=[]
    for cue in flows:
        frames=[cue_frame(cue,u) for u in (.20,.5,.80)]
        for index,(x,y,w,h) in enumerate(movie.film["rects"][cue["layout"]]):
            # Exclude captions, numeric balances, time ruler and the panel edge.
            box=tuple(round(SCALE*n) for n in (x+w*.15,y+h*.18,x+w*.86,y+h*.85))
            ims=[np.asarray(read_frame(paths,f).crop(box),dtype=np.float32) for f in frames]
            changes=[np.abs(b-a).max(axis=2) for a,b in zip(ims,ims[1:])]
            ratios=[round(float(np.mean(arr>12)),6) for arr in changes]
            require(max(ratios)>.002 and min(ratios)>.0006,
                    f"No material motion in {cue['id']} panel {index+1}: {ratios}")
            results.append(dict(cue=cue["id"],panel=index+1,frames=frames,box=box,changed_fraction=ratios))
    return results


def audio_check(ff,path,movie):
    """Compare the delivered stereo track, in time, with the actual pre-duck music PCM."""
    hz = 16000
    def decode_pcm(file):
        args = [ff, "-v", "error", "-nostdin", "-i", file, "-map", "0:a:0",
                "-ac", "2", "-ar", str(hz), "-f", "f32le", "pipe:1"]
        return np.frombuffer(command(args).stdout, dtype="<f4").reshape(-1, 2)
    got = decode_pcm(path)
    reference = decode_pcm(ROOT / "work/music-review/music.wav")
    analysis = json.loads((ROOT/movie.film["music"]["analysis"]).read_text(encoding="utf-8"))
    reference = runpy.run_path(str(ROOT/"score_loop.py"))["extend_pcm"](
        reference, hz, analysis["repeat"], movie.film["music"]["repeat_count"])
    seconds = len(got)/hz
    expected = movie.film["total_frames"]/movie.film["fps"]
    require(abs(seconds-expected)<.055, "Audio and picture durations differ")
    require(abs(len(reference)/hz-expected)<.04, "Music edit does not cover the picture")
    cue = movie.byid["cash77"]
    start,end = (cue[k]/movie.film["fps"] for k in ("start","end"))
    gains,similarity = {False:[],True:[]}, []
    for second in range(1, int(expected)-1):
        if start-1.5 < second < start+.5 or end-1 < second < end+1:
            continue
        i = second*hz
        a,b = reference[i:i+hz],got[i:i+hz]
        if np.mean(a*a)<1e-6:
            continue
        dots = np.sum(a*b,axis=0,dtype=np.float64)
        aa = np.sum(a*a,axis=0,dtype=np.float64)
        bb = np.sum(b*b,axis=0,dtype=np.float64)
        similarity.append(float(np.min(dots/np.sqrt(aa*bb))))
        gains[start<=second and second+1<=end].append(float(20*np.log10(np.mean(dots/aa))))
    require(len(similarity)>180 and min(similarity)>.93, "Encoded audio is not in sync with the measured stereo edit")
    unducked,ducked = (float(np.median(gains[k])) for k in (False,True))
    require(abs(unducked+1.2)<.20 and abs(ducked-unducked+6)<.20, "Cash-77 music reduction mismatch")
    return {"decoded_seconds":seconds, "min_stereo_correlation":min(similarity),
            "duck_relative_db":ducked-unducked,"base_gain_db":unducked}


def review_samples(movie,paths,out,selected):
    font=ImageFont.truetype(str(ROOT/"assets/fonts/SourceHanSansSC-VF.otf"),17)
    board=Image.new("RGB",(5*270,2*534),(13,16,22))
    d=ImageDraw.Draw(board); details=[]
    frames_dir=out/"samples";frames_dir.mkdir(exist_ok=True)
    for i,f in enumerate(selected):
        state=movie.state(f); im=read_frame(paths,f)
        im.save(frames_dir/f"{i+1:02}_{f:04}.png")
        x,y=i%5*270,i//5*534
        board.paste(im.resize((270,480),Image.Resampling.LANCZOS),(x,y))
        t=f/movie.film["fps"]
        d.text((x+6,y+487),f"{int(t//60):02}:{t%60:05.2f}   F{f:04}",font=font,fill="#CFE8E0")
        d.text((x+6,y+509),state["cue"]["heading"],font=font, fill="#EDEFF3")
        details.append(dict(frame=f,seconds=round(t,3),cue=state["shot"],
                            panels=[dict(key=p["key"],progress=round(p["progress"],4),
                                         expected_balances=p["balances"]) for p in state["panels"]]))
    board.save(out/"十帧抽查.jpg",quality=94,subsampling=0)
    return details


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path,nargs="?",default=OUT/FILM_NAME)
    parser.add_argument("--ffmpeg",type=Path)
    parser.add_argument("--require-chapters",action="store_true")
    parser.add_argument("--out",type=Path,default=ATLAS.parent/"qa")
    opt=parser.parse_args()
    ff=opt.ffmpeg or os.environ.get("FFMPEG_EXE") or shutil.which("ffmpeg")
    if not ff:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    data=json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))
    movie=Movie(data)
    frame_count=movie.film["total_frames"]
    require(frame_count == round(movie.film["music"]["duration"]*30) and movie.film["fps"]==30, "Unexpected timeline length")
    opt.out.mkdir(parents=True,exist_ok=True)
    summary=inspect_streams(ff,opt.video,movie,opt.require_chapters)
    summary["hold_table"]=read_hold_table(movie,opt.video.parent/"字幕停留时长自查.csv")
    summary["music_events"]=verify_music_events(movie,opt.video.parent/"节拍对齐.csv")
    flows=[c for c in movie.cues if c["id"].endswith("_flow")]
    require(len(flows)>=6,"Missing transfer cues")
    midpoints={cue_frame(c,.5) for c in movie.cues}
    named=["opening_title","year_basis","ratio_up_target","ratio_down_flow","smart_up_flow",
           "smart_down_flow","defense_flow","active_flow","cash77","summary"]
    samples=[cue_frame(movie.byid[q],u) for q,u in zip(named,(.62,.51,.52,.37,.62,.55,.45,.52,.55,.54))]
    selected=sorted(midpoints|set(samples)|{cue_frame(c,u) for c in flows for u in (.20,.80)})
    reveal_frames={c["start"]+c["reveal_delay_frames"]+offset
                   for c in movie.cues if c["reveal_delay_frames"]
                   for offset in (-1,movie.film["fade_frames"]+1)}
    event_frames={evt['frame']+d for evt in movie.film['events'] if evt['cue']!='drop'
                  and evt['kind'] not in ('管内流动','转场') for d in (-1,0,1,2)}
    opening_frames = range(movie.film["opening_action_frame"]+1)
    cards = {f: c for c in movie.cues if c['layout']=='card'
             for f in (c['start'],cue_frame(c,.5),c['end']-1)}
    cards[2*movie.film['fps']] = movie.byid['opening_title']
    selected=sorted(set(selected)|reveal_frames|event_frames|set(opening_frames)|cards.keys())
    with tempfile.TemporaryDirectory(dir=opt.out) as temp:
        files=decode(ff,opt.video,selected,Path(temp),movie.film["total_frames"])
        summary["samples"]=review_samples(movie,files,opt.out,samples)
        summary["transfers"]=motion(movie,files,flows)
        summary["subtitles"]=verify_subtitles(movie,files)
        summary["delayed_reveals"]=verify_reveals(movie,files)
        summary["projected_annotations"] = verify_annotations(movie,files)
        summary['visible_onsets'] = inspect_visible_onsets(movie,files)
        summary['black_cards'] = inspect_cards(movie,files,cards)
        summary['first_opening_frame'] = inspect_opening(movie,files)
    summary["decoded_frames"]=frame_count
    summary["audio_check"]=audio_check(ff,opt.video,movie)
    (opt.out/"encoded-check.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    print(f"{frame_count} decoded frames; {len(summary['subtitles'])} caption cues; "
          f"{len(summary['transfers'])} active transfer regions; {len(samples)} QA images. {opt.out}")


if __name__=="__main__":
    main()
