"""Measure Impetus, extend one interior phrase, and remeasure the actual music edit.

Use Python 3.12 and librosa 0.11.0. Run with Python's -P option so the
project's independently executable numbers.py does not mask stdlib numbers.
"""
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/music-review"
sys.path.insert(0, str(WORK / "deps"))
os.environ.setdefault("NUMBA_CACHE_DIR", str(WORK / "numba"))
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
import librosa
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SR, ANALYSIS_RATE, HOP = 48000, 12000, 120
STEP = HOP / ANALYSIS_RATE


def measure(stereo):
    mono = resample_poly(stereo.mean(axis=1), 1, 4)
    mel = librosa.feature.melspectrogram(y=mono, sr=ANALYSIS_RATE, n_fft=1024,
                                          hop_length=HOP, n_mels=64)
    logmel = librosa.power_to_db(mel, ref=np.max)
    onset = librosa.onset.onset_strength(S=logmel, sr=ANALYSIS_RATE, hop_length=HOP, n_fft=1024)
    curves = []
    for pos in range(200, len(onset) - 1600, 800):
        x = onset[pos:pos+1600]
        curves.append(librosa.autocorrelate(x-x.mean(), max_size=149) / (x.var() * len(x) + 1e-7))
    # Choose the moderate-time conducting pulse. A less sparse subdivision
    # at half this period is present throughout the percussive middle section.
    correlation = np.median(curves, axis=0)
    lag = 64 + int(np.argmax(correlation[64:111]))
    tempo = 60 / (lag * STEP)
    _, beats = librosa.beat.beat_track(onset_envelope=onset, sr=ANALYSIS_RATE,
                                       hop_length=HOP, bpm=tempo, tightness=400, trim=True)
    chroma = librosa.feature.chroma_stft(y=mono, sr=ANALYSIS_RATE, n_fft=2048,
                                         hop_length=HOP, tuning=0)
    mfcc = librosa.feature.mfcc(S=logmel, n_mfcc=12)
    desc = np.vstack([chroma, librosa.util.normalize(mfcc, axis=1)])
    sync = librosa.util.sync(desc, beats, pad=False)
    clusters = librosa.segment.agglomerative(sync, int(round(len(stereo) / SR / 20)))
    # Frame zero of the clustering is the start of its supplied feature array,
    # not a detected change. Report file boundaries separately.
    changes = [round(float(beats[i]*STEP), 6) for i in clusters[1:]]
    strengths = np.sqrt(np.mean(stereo[:SR].reshape(-1,48,2)**2, axis=(1,2)))
    first_sound = float(np.flatnonzero(strengths > 10**(-54/20))[0]) / 1000
    return dict(beats=beats, changes=changes, chroma=chroma, mel=logmel,
                tempo=tempo, onset=first_sound, autocorr=float(correlation[lag]))


def choose_repeat(features, duration):
    b, mel, chroma = [features[k] for k in ('beats','mel','chroma')]
    ar = np.arange(-300,301,10)
    candidates = []
    # Search multiples of eight beats. Compare both sides of a prospective
    # downbeat-equivalent junction, including sustained notes and orchestration.
    for n in range(32, 81, 8):
        for i in range(16, len(b)-n-16):
            j = i+n
            a, end = b[[i,j]]
            length = duration + (end-a)*STEP
            if a*STEP < 23 or end*STEP > duration-25 or not 254.4 <= length <= 259.8:
                continue
            spectral = float(np.abs(mel[:,a+ar]-mel[:,end+ar]).mean())
            ca, cb = chroma[:,a+ar], chroma[:,end+ar]
            harmonic = float(1-np.mean(np.sum(ca*cb, axis=0) /
                              (np.linalg.norm(ca,axis=0)*np.linalg.norm(cb,axis=0)+1e-8)))
            score = spectral + harmonic*25 + abs(length-256.9)*.08
            candidates.append((score, i, j, spectral, harmonic))
    score, i, j, spectral, harmonic = min(candidates)
    return dict(source_in_seconds=round(float(b[i]*STEP),6), source_out_seconds=round(float(b[j]*STEP),6),
                counted_beats=j-i, beat_index_from_zero=[i,j], matching_window_seconds=6,
                mean_spectral_difference_db=spectral, mean_chroma_cosine=float(1-harmonic),
                crossfade_seconds=.12)


def edit_audio(stereo, repeat):
    a, b = [round(repeat[key]*SR) for key in ("source_in_seconds","source_out_seconds")]
    edit = np.concatenate([stereo[:b],stereo[a:]], axis=0)
    half = round(repeat["crossfade_seconds"]*SR/2)
    w = (.5-.5*np.cos(np.linspace(0,np.pi,2*half,dtype=np.float32)))[:, None]
    edit[b-half:b+half] = stereo[b-half:b+half]*(1-w) + stereo[a-half:a+half]*w
    return edit


def write_sections(dest, analysis):
    changes = set(analysis['section_times'][1:-1])
    spans = analysis['source_mapping']
    points = sorted(changes | {s['out_start'] for s in spans} | {analysis['duration']})
    with dest.open('w', newline='', encoding='utf-8-sig') as stream:
        tab = csv.writer(stream)
        tab.writerow(['区间','母带入点（秒）','母带出点（秒）','入点依据','出点依据','原曲映射','原曲入点（秒）','原曲出点（秒）'])
        def kind(t):
            labels = []
            if t in (0,analysis['duration']): labels.append('文件边界')
            if t in changes: labels.append('librosa 音色与和声分段')
            if t == spans[1]['out_start']: labels.append('乐句重复接入（120 ms 交叉淡化）')
            if t == spans[2]['out_start']: labels.append('原曲连续续接')
            return ' / '.join(labels)
        for i,(a,b) in enumerate(zip(points,points[1:]),1):
            span = next(s for s in reversed(spans) if s['out_start'] <= a)
            diff = span['source_start']-span['out_start']
            tab.writerow([i, f'{a:.6f}', f'{b:.6f}', kind(a), kind(b),span['type'],
                          f'{a+diff:.6f}', f'{b+diff:.6f}'])


def main():
    WORK.mkdir(exist_ok=True, parents=True)
    src = ROOT / 'impetus-sky-toes-main-version-03-33-9895.mp3'
    ff = os.environ.get("FFMPEG_EXE") or shutil.which("ffmpeg")
    if not ff:
        sys.path.insert(0, str(ROOT/"work/stage3/encoding"))
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    source_wav = WORK / 'source.wav'
    subprocess.run([str(ff),'-v','error','-y','-i',str(src),'-map','0:a:0',
                    '-ar',str(SR),'-ac','2','-c:a','pcm_f32le',str(source_wav)],check=True)
    stereo, rate = sf.read(source_wav, dtype='float32')
    assert rate == SR
    source = measure(stereo)
    original_duration = len(stereo)/SR
    repeat = choose_repeat(source, original_duration)
    edit = edit_audio(stereo,repeat)
    path = WORK / 'music.wav'
    sf.write(path, edit, SR, subtype='PCM_24')
    decoded,rate = sf.read(path, dtype='float32')
    final = measure(decoded)
    duration = len(decoded)/SR
    a,b=repeat['source_in_seconds'],repeat['source_out_seconds']
    continuation=round(b+(b-a),6)
    analysis = dict(source_file=src.name, source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
                    edit_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    duration=duration, sample_rate=rate, source_duration=original_duration,
                    librosa_version=librosa.__version__, measured_bpm=final['tempo'],
                    opening_onset=final['onset'], analysis_sample_rate=ANALYSIS_RATE, hop_length=HOP,
                    onset_method='1 ms stereo RMS first above -54 dBFS',
                    beat_method='mel positive spectral flux; median 16 s onset autocorrelation selects conducting pulse; librosa.beat.beat_track on the decoded edit PCM, trim=True',
                    section_method='librosa.segment.agglomerative with beat-synchronous chroma and 12 MFCCs; section_times includes file beginning and end',
                    repeat=repeat, source_measured_bpm=source['tempo'],
                    source_beat_times=np.round(source['beats']*STEP,6).tolist(),
                    source_section_times=[0.,*source['changes'],original_duration],
                    beat_times=np.round(final['beats']*STEP,6).tolist(),
                    section_times=[0.,*final['changes'],duration],
                    source_mapping=[dict(type='原曲前段',out_start=0.,out_end=b,source_start=0.,source_end=b),
                                    dict(type='重复乐句',out_start=b,out_end=continuation,source_start=a,source_end=b),
                                    dict(type='原曲续段及尾奏',out_start=continuation,out_end=duration,source_start=b,source_end=original_duration)])
    assert 0 < analysis['beat_times'][0] < .25 and 254.4 <= duration <= 260
    dest = ROOT / 'assets/music/analysis.json'
    dest.parent.mkdir(exist_ok=True,parents=True)
    temp=dest.with_suffix('.tmp')
    temp.write_text(json.dumps(analysis,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    temp.replace(dest)
    folder=ROOT/'deliverables/music-review'
    folder.mkdir(exist_ok=True,parents=True)
    write_sections(folder/'音乐段落.csv',analysis)
    print('Measured',len(analysis['beat_times']),'beats;',analysis['beat_times'][:6],
          'section boundaries:',analysis['section_times'],'length',duration,'repeat',repeat,flush=True)


if __name__=='__main__':
    main()
