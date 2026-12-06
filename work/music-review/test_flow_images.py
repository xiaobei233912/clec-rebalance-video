"""Compare the six source-lumen onsets in an independently decoded, lossless cut reel."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"overlay"),str(Path(__file__).resolve().parent)]
from build_animatic import FF, FILM_NAME, OUT
from check_flow_onsets import inspect


def main():
    film = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))["film"]
    cuts = [cue for cue in film["cues"] if cue["id"].endswith("_flow")]
    movie = OUT/FILM_NAME
    observed = inspect(film, movie)
    groups = [f"between(n,{c['start']-1},{c['start']+39})" for c in cuts]
    with tempfile.TemporaryDirectory() as tmp:
        reel = Path(tmp)/"flow.mkv"
        subprocess.run([FF, "-v","error","-i",str(movie),"-an","-vf",
                        "select='"+"+".join(groups)+"',setpts=N/(30*TB)",
                        "-r","30","-c:v","ffv1",str(reel)],check=True)
        local = [dict(c, start=i*41+1) for i,c in enumerate(cuts)]
        clipped = inspect(dict(cues=local, rects=film["rects"]), reel)
    for key, row in observed.items():
        assert abs(row["delay_frames"]-clipped[key]["delay_frames"])<=1, key
    print(f"Verified {len(observed)} native source-inlet onsets across {len(cuts)} transfers.")


if __name__ == "__main__":
    main()
