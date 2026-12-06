"""Compose the readability review from timeline.json and the Cycles sample sequences.

Run with the project Pillow/NumPy Python: build_animatic.py chapter 0 [1 ...],
then build_animatic.py finish. Each chapter may be regenerated independently.
"""
import argparse
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import wave
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/readability-v2/edit"
OUT = ROOT / "deliverables/readability-v2"
sys.path[:0] = [str(ROOT/"scene"), str(ROOT/"overlay"), str(ROOT/"work/stage3/encoding")]
from atlas_sample import Atlas
from movie import Movie
from pipe_onset import light_inlet
FF = os.environ.get("FFMPEG_EXE") or shutil.which("ffmpeg")
if not FF:
    import imageio_ffmpeg
    FF = imageio_ffmpeg.get_ffmpeg_exe()
BLENDER = os.environ.get("BLENDER_EXE") or shutil.which("blender") or str(
    Path(os.environ.get("ProgramFiles", "")) / "Blender Foundation/Blender 5.3/blender.exe")
W, H = 540, 960


def checked_timeline():
    data = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))
    if data != runpy.run_path(str(ROOT/"numbers.py"))["timeline"]():
        raise ValueError("Time and amount data differ from the validated generator")
    return data


def stage_background():
    yy, xx = np.ogrid[:H,:W]
    radial = np.exp(-1.7*(((xx-252)/405)**2 + ((yy-370)/525)**2))
    return Image.fromarray(np.uint8(np.rint(np.array([7,8,11]) +
        radial[:,:,None]*np.array([7,9,12]))))


@lru_cache(maxsize=6)
def edge_feather(w,h):
    yy,xx=np.ogrid[:h,:w]
    dist = np.minimum(np.minimum(xx,w-1-xx)/7, np.minimum(yy/8,(h-1-yy)/10))
    t=np.clip(dist,0,1)
    return np.float32(t*t*(3-2*t))[:,:,None]


def place(background, panel, rect, opening=False):
    x,y,w,h = rect
    if panel.size!=(w,h):
        panel=panel.resize((w,h),Image.Resampling.LANCZOS)
    pixels=np.asarray(panel,dtype=np.int16)
    if opening:
        # During the macro dolly the glass runs beyond the aperture, so its
        # edges cannot be used as blank studio reference pixels.
        adjusted=pixels
    else:
        left=np.median(pixels[:,:3],axis=1)
        right=np.median(pixels[:,-3:],axis=1)
        # A close-up can put a cylinder against one edge. Read the opposite
        # cyclorama edge, otherwise its level is subtracted across the whole row.
        empty=np.where((left.sum(1)<right.sum(1))[:,None],left,right).astype(np.int16)[:,None,:]
        adjusted=pixels-empty
    region=np.asarray(background.crop((x,y,x+w,y+h)),dtype=np.int16)
    weight=edge_feather(w,h)
    delta=(adjusted-region if opening else adjusted)*weight
    background.paste(Image.fromarray(np.uint8((region+delta).round().clip(0,255))), (x,y))


def writer(directory, stem, fmt, codec, fps, stack):
    log=stack.enter_context((directory/(stem+".log")).open("wb"))
    cmd=[FF,"-nostdin","-loglevel","error","-y","-f","rawvideo","-pixel_format",fmt,
         "-video_size",f"{W}x{H}","-framerate",str(fps),"-i","pipe:0","-an",*codec,str(directory/stem)]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log,bufsize=2**21)
    stack.callback(lambda:proc.kill() if proc.poll() is None else None)
    return proc


def close_writers(writers):
    for proc in writers:
        proc.stdin.close()
    if any([p.wait() for p in writers]):
        raise RuntimeError("Video track encoding failed; inspect chapter logs")


class FrameRenderer:
    """The still proof and the VSE input tracks use identical pixels and projections."""

    def __init__(self, data):
        self.movie = Movie(data)
        self.atlas = Atlas(ROOT / "work/v3r2/anim")
        self.summary = Atlas(ROOT / "work/stage3-r3/anim")
        self.backdrop = stage_background()
        self.black = Image.new("RGB", self.backdrop.size)
        self.last_key = None

    def tracks(self, frame):
        state = self.movie.state(frame)
        cue = state["cue"]
        age = frame - cue["start"]
        panels = [(p["key"], p["progress"], tuple(p["rect"])) for p in state["panels"]]
        flowing = cue["id"].endswith("_flow")
        inlet_age = age if flowing and any(u < 1/24 for _, u, _ in panels) else None
        key = (panels, inlet_age)
        if key != self.last_key:
            picture = self.backdrop.copy()
            anchors = {}
            for visual, progress, rect in panels:
                source = self.summary if (self.summary.root/visual/"index.json").is_file() and cue["layout"] == "grid" else self.atlas
                image, info = source.get(visual, progress)
                anchors[visual] = info
                if inlet_age is not None and progress < 1/24 and "capsule" not in info:
                    image = light_inlet(image, source, visual, progress, age)
                if visual == "opening_full" and image.size == picture.size:
                    picture = image.copy()
                else:
                    place(picture, image, rect, visual == "opening")
            self.picture, self.anchors, self.last_key = picture, anchors, key
        picture = self.picture
        film = self.movie.film
        ch = cue["chapter"]
        start, end = film["chapter_starts"][ch:ch+2]
        distance = min(frame-start if ch else 999, end-1-frame if ch < len(film["chapter_names"])-1 else 999)
        if distance < 10:
            picture = picture.filter(ImageFilter.GaussianBlur(5*(1-distance/10)**2))
        gain = min(1., max(0., (frame-film["opening_action_frame"]+1)/15), (film["total_frames"]-1-frame)/28)
        if gain < 1:
            picture = Image.blend(self.black, picture, gain)
        text = self.movie.overlay(frame, state, self.anchors)
        if frame > film["total_frames"]-30:
            text.putalpha(text.getchannel("A").point(lambda v: round(v*gain)))
        return picture, text


def review_frames(movie):
    # Opening proof inside the first three seconds. All other proofs are fully readable.
    cuts = {"opening_title": None, "asset_qqq": .72, "asset_qld": .72, "asset_cash": .72, "year_basis": .6,
            "ratio_up_target": .5, "ratio_up_flow": .63, "ratio_down_target": .5,
            "ratio_down_flow": .62, "smart_up_market": .90, "smart_profit": .55, "smart_up_flow": .62,
            "smart_down_market": .90, "smart_down_flow": .62, "defense_title": .6, "recall_up": .6,
            "defense_decide": .55, "defense_flow": .68, "defense_result": .58,
            "active_title": .6, "recall_down": .55, "active_decide": .55, "active_flow": .68,
            "active_result": .55, "cash77": .60, "summary": .55}
    missing = cuts.keys() - movie.byid.keys()
    if missing:
        raise ValueError(f"Review shots missing from the timeline: {sorted(missing)}")
    for cue in movie.cues:
        name = cue["id"]
        if name not in cuts:
            continue
        fraction = cuts[name]
        frame = (min(2*movie.film["fps"], cue["end"]-1) if fraction is None else
                 cue["start"] + round((cue["end"]-1-cue["start"])*fraction))
        if not cue["start"] <= frame < cue["end"]:
            raise ValueError(f"Missing opening hook by two seconds: {name}")
        yield frame, name


def build_stills(data):
    renderer = FrameRenderer(data)
    directory = OUT/"stills"
    directory.mkdir(parents=True, exist_ok=True)
    for index, (frame, name) in enumerate(review_frames(renderer.movie), 1):
        picture, text = renderer.tracks(frame)
        still = Image.alpha_composite(picture.convert("RGBA"), text).convert("RGB")
        still.save(directory/f"{index:02d}-{name}.png")
    print(directory)


def build_chapter(data, ch):
    film=data["film"]
    start,end=film["chapter_starts"][ch:ch+2]
    directory=WORK/f"{ch:02}"
    directory.mkdir(exist_ok=True,parents=True)
    renderer = FrameRenderer(data)
    with ExitStack() as stack:
        photo=writer(directory,"photography.mkv","rgb24",[
            "-c:v","libx264rgb","-threads","2","-crf","0","-preset","ultrafast","-g","30"],film["fps"],stack)
        titles=writer(directory,"typography.mov","rgba",[
            "-c:v","qtrle","-threads","2","-pix_fmt","argb"],film["fps"],stack)
        for frame in range(start,end):
            picture, text = renderer.tracks(frame)
            photo.stdin.write(picture.tobytes())
            titles.stdin.write(text.tobytes())
        close_writers([photo,titles])
    with (directory/"vse.log").open("wb") as log:
        subprocess.run([BLENDER,"-b","-t","4","--factory-startup","--python-exit-code","1",
                        "-P",str(ROOT/"overlay/animatic_vse.py"),"--",str(directory)],
                       stdout=log,stderr=subprocess.STDOUT,check=True)
    print(f"Chapter {ch} complete: {end-start} frames",flush=True)


def mix_music(film):
    """Mix the measured stereo edit on the sample clock shared with the picture."""
    rate = 48000
    fps = film["fps"]
    length = round(film["total_frames"] * rate / fps)
    source = ROOT / "work/music-review/music.wav"
    analysis = json.loads((ROOT / film['music']['analysis']).read_text(encoding='utf-8'))
    for path, field in ((source, 'edit_sha256'), (ROOT/analysis['source_file'], 'source_sha256')):
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != analysis[field]:
                raise ValueError(f'Music differs from the measured file: {path.name}')
    raw = subprocess.run([FF, "-v", "error", "-nostdin", "-i", str(source), "-map", "0:a:0",
                          "-ac", "2", "-ar", str(rate), "-f", "f32le", "pipe:1"],
                         stdout=subprocess.PIPE, check=True).stdout
    audio = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
    extend_pcm = runpy.run_path(str(ROOT/"score_loop.py"))["extend_pcm"]
    audio = extend_pcm(audio, rate, analysis["repeat"], film["music"]["repeat_count"])
    if abs(len(audio) - length) > rate / fps:
        raise ValueError("Edited music and timeline must end within one picture frame")
    cue = next(c for c in film["cues"] if c["id"] == "cash77")
    start = cue["start"] / fps
    end = cue["end"] / fps
    duration = length / rate
    target = WORK / "music-mix.wav"
    with wave.open(str(target), "wb") as output:
        output.setparams((2, 2, rate, length, "NONE", "not compressed"))
        for i in range(0, length, rate):
            n = min(rate, length-i)
            t = (i + np.arange(n)) / rate
            # Reach -6 dB on the first frame of the two decisions and keep
            # the reduction until the last. Return smoothly to the music bed.
            duck = np.interp(t, [start-.40, start, end, end+.50], [0, -6, -6, 0])
            # Retain the natural coda and let the final tail follow picture.
            fade = np.clip((duration-t) / .90, 0, 1)
            gain = 10 ** ((duck-1.2)/20) * fade
            block = np.zeros((n, 2), dtype=np.float32)
            available = audio[i:i+n]
            block[:len(available)] = available * gain[:len(available), None]
            output.writeframesraw(np.int16(np.rint(np.clip(block, -1, 1)*32767)).tobytes())
    return target


def finish(data):
    film=data["film"]
    OUT.mkdir(exist_ok=True,parents=True)
    music = mix_music(film)
    chapters=list(zip(film["chapter_starts"],film["chapter_starts"][1:],film["chapter_names"]))
    meta=[";FFMETADATA1","title=CLEC 四种再平衡方式 · 动态预览"]
    for start,end,label in chapters:
        meta.extend(["[CHAPTER]",f"TIMEBASE=1/{film['fps']}",f"START={start}",f"END={end}","title="+label])
    (WORK/"chapters.ffmeta").write_text("\n".join(meta)+"\n",encoding="utf-8")
    (WORK/"concat.txt").write_text("".join(f"file '{i:02}/picture.mp4'\nduration {(end-start)/film['fps']:.9f}\n"
                                          for i,(start,end,_) in enumerate(chapters)),encoding="ascii")
    target=OUT/"CLEC-调仓四法.mp4"
    temp=WORK/"mux.mp4"
    subprocess.run([FF,"-loglevel","error","-y","-f","concat","-safe","0","-i",str(WORK/"concat.txt"),
                    "-i",str(music),"-i",str(WORK/"chapters.ffmeta"),
                    "-map","0:v:0","-map","1:a:0","-map_metadata","2","-map_chapters","2",
                    "-c:v","copy","-c:a","aac","-b:a","256k","-movflags","+faststart",
                    "-video_track_timescale","30000",str(temp)],check=True)
    temp.replace(target)
    print(target)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["stills","chapter","finish"])
    parser.add_argument("chapters",type=int,nargs="*")
    args=parser.parse_args()
    data=checked_timeline()
    if args.action=="stills":build_stills(data)
    elif args.action=="finish":finish(data)
    else:
        for ch in args.chapters or range(7):
            build_chapter(data,ch)
