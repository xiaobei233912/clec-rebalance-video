"""Compose the native 1080×1920 film from the timed captions and Cycles photography.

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
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/apple-polish-v3/edit"
OUT = ROOT / "deliverables/apple-polish-v3"
ATLAS = WORK.parent / "atlas"
FILM_NAME = "CLEC-四种再平衡策略-1080p.mp4"
sys.path[:0] = [str(ROOT/"scene"), str(ROOT/"overlay"), str(ROOT/"work/stage3/encoding")]
from atlas_sample import Atlas
from movie import Movie, SCALE, SIZE
from pipe_onset import light_inlet
FF = os.environ.get("FFMPEG_EXE") or shutil.which("ffmpeg")
if not FF:
    import imageio_ffmpeg
    FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H = SIZE


def native_rect(rect):
    return tuple(round(n*SCALE) for n in rect)


def checked_timeline():
    data = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))
    if data != runpy.run_path(str(ROOT/"numbers.py"))["timeline"]():
        raise ValueError("Time and amount data differ from the validated generator")
    return data


def stage_background():
    yy, xx = np.ogrid[:H,:W]
    radial = np.exp(-1.7*(((xx/SCALE-270)/405)**2 + ((yy/SCALE-365)/525)**2))
    return Image.fromarray(np.uint8(np.rint(np.array([4,5,7]) +
        radial[:,:,None]*np.array([7,8,11]))))


@lru_cache(maxsize=6)
def edge_feather(w,h):
    yy,xx=np.ogrid[:h,:w]
    dist = np.minimum(np.minimum(xx,w-1-xx)/(7*SCALE), np.minimum(yy/(8*SCALE),(h-1-yy)/(10*SCALE)))
    t=np.clip(dist,0,1)
    return np.float32(t*t*(3-2*t))[:,:,None]


def place(background, panel, rect):
    x,y,w,h = rect
    if panel.width<w or panel.height<h:
        raise ValueError(f"Native Cycles plate {panel.size} is smaller than destination {(w,h)}")
    if panel.size!=(w,h):
        panel=panel.resize((w,h),Image.Resampling.LANCZOS)
    pixels=np.asarray(panel,dtype=np.int16)
    left=np.median(pixels[:,:3],axis=1)
    right=np.median(pixels[:,-3:],axis=1)
    # A close-up can place a glass against the edge. Use the darker studio
    # edge as the exposure reference for each scanline.
    empty=np.where((left.sum(1)<right.sum(1))[:,None],left,right).astype(np.int16)[:,None,:]
    adjusted=pixels-empty
    region=np.asarray(background.crop((x,y,x+w,y+h)),dtype=np.int16)
    weight=edge_feather(w,h)
    delta=adjusted*weight
    background.paste(Image.fromarray(np.uint8((region+delta).round().clip(0,255))), (x,y))


class FrameRenderer:
    """The proof and the final encode share the same native composite."""

    def __init__(self, data):
        self.movie = Movie(data)
        self.atlas = Atlas(ATLAS)
        self.backdrop = stage_background()
        self.black = Image.new("RGB", self.backdrop.size)
        self.last_key = None

    def tracks(self, frame):
        state = self.movie.state(frame)
        cue = state["cue"]
        if cue["layout"] == "card":
            self.anchors = {}
            self.last_key = None
            return self.black, self.movie.overlay(frame, state, {})
        age = frame - cue["start"]
        panels = [(p["key"], p["progress"], native_rect(p["rect"])) for p in state["panels"]]
        flowing = cue["id"].endswith("_flow")
        inlet_age = age if flowing and any(u < 1/24 for _, u, _ in panels) else None
        key = (panels, inlet_age)
        if key != self.last_key:
            picture = self.backdrop.copy()
            anchors = {}
            for visual, progress, rect in panels:
                image, info = self.atlas.get(visual, progress)
                if image.size != tuple(info["size"]):
                    raise ValueError(f"{visual}: photography and projected dimensions differ")
                anchors[visual] = info
                if inlet_age is not None and progress < 1/24 and "capsule" not in info:
                    image = light_inlet(image, self.atlas, visual, progress, age)
                place(picture, image, rect)
            self.picture, self.anchors, self.last_key = picture, anchors, key
        picture = self.picture
        film = self.movie.film
        ch = cue["chapter"]
        start, end = film["chapter_starts"][ch:ch+2]
        distance = min(frame-start if ch else 999, end-1-frame if ch < len(film["chapter_names"])-1 else 999)
        if distance < 10:
            picture = picture.filter(ImageFilter.GaussianBlur(3*SCALE*(1-distance/10)**2))
        gain = min(1., (film["total_frames"]-1-frame)/28)
        if age < 12:
            i = self.movie.cues.index(cue)
            if i and self.movie.cues[i-1]["layout"] == "card":
                gain *= 1-(1-age/12)**3
        if gain < 1:
            picture = Image.blend(self.black, picture, gain)
        text = self.movie.overlay(frame, state, self.anchors)
        return picture, text

    def composite(self, frame):
        picture, ink = self.tracks(frame)
        if not ink.getbbox():
            return picture
        result = picture.copy()
        result.paste(ink, (0,0), ink.getchannel("A"))
        return result


def review_frames(movie):
    # Opening proof inside the first three seconds. All other proofs are fully readable.
    cuts = {"opening_title": None, "asset_qqq": .72, "asset_qld": .72, "asset_cash": .72, "year_basis": .6,
            "ratio_up_target": .5, "ratio_up_flow": .63, "ratio_down_target": .5,
            "ratio_down_flow": .62, "smart_up_market": .90, "smart_profit": .55, "smart_up_flow": .62,
            "smart_down_market": .90, "smart_down_flow": .62, "defense_title": .6, "recall_up": .6,
            "defense_decide": .55, "defense_flow": .68, "defense_result": .58,
            "chapter_active": .6, "recall_down": .55, "active_decide": .55, "active_flow": .68,
            "active_result": .55, "cash77": .60, "summary": .55}
    missing = cuts.keys() - movie.byid.keys()
    if missing:
        raise ValueError(f"Review shots missing from the timeline: {sorted(missing)}")
    # Preserve the v2 review numbers (01, 07, 12, 26) for side-by-side review.
    cuts.update({"opening_question": .50, "chapter_ratio": .5, "chapter_smart": .5,
                 "chapter_defense": .5, "smart_down_d": .5,
                 "ratio_up_end": .5, "smart_up_end": .5})
    for name, fraction in cuts.items():
        cue = movie.byid[name]
        frame = (min(2*movie.film["fps"], cue["end"]-1) if fraction is None else
                 cue["start"] + round((cue["end"]-1-cue["start"])*fraction))
        if not cue["start"] <= frame < cue["end"]:
            raise ValueError(f"Missing opening hook by two seconds: {name}")
        yield frame, name


def build_stills(data):
    renderer = FrameRenderer(data)
    directory = OUT/"stills"
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for index, (frame, name) in enumerate(review_frames(renderer.movie), 1):
        path = directory/f"{index:02d}-{name}.png"
        renderer.composite(frame).save(path)
        entries.append(dict(file=path.name, frame=frame, cue=name,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    (OUT/"stills.json").write_text(json.dumps(entries, indent=2)+"\n", encoding="utf-8")
    print(directory)


def build_chapter(data, ch):
    film=data["film"]
    start,end=film["chapter_starts"][ch:ch+2]
    directory=WORK/f"{ch:02}"
    directory.mkdir(exist_ok=True,parents=True)
    renderer = FrameRenderer(data)
    temp = directory/"picture.partial.mp4"
    cmd = [FF,"-hide_banner","-v","error","-nostdin","-y","-f","rawvideo","-pix_fmt","rgb24",
           "-s",f"{W}x{H}","-r",str(film["fps"]),"-i","pipe:0","-an","-vf",
           "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-colorspace","bt709","-color_trc","iec61966-2-1","-color_primaries","bt709",
           "-c:v","libx264","-crf","17","-preset","medium","-g","60","-threads","4",str(temp)]
    with (directory/"encode.log").open("wb") as log, subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stderr=log) as encoder:
        try:
            for frame in range(start,end):
                encoder.stdin.write(renderer.composite(frame).tobytes())
        except BaseException:
            encoder.kill()
            raise
        finally:
            encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError(f"Chapter {ch} encoding failed; see {log.name}")
    temp.replace(directory/"picture.mp4")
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
    meta=[";FFMETADATA1","title=CLEC 四种再平衡策略"]
    for start,end,label in chapters:
        meta.extend(["[CHAPTER]",f"TIMEBASE=1/{film['fps']}",f"START={start}",f"END={end}","title="+label])
    (WORK/"chapters.ffmeta").write_text("\n".join(meta)+"\n",encoding="utf-8")
    (WORK/"concat.txt").write_text("".join(f"file '{i:02}/picture.mp4'\nduration {(end-start)/film['fps']:.9f}\n"
                                          for i,(start,end,_) in enumerate(chapters)),encoding="ascii")
    target=OUT/FILM_NAME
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
