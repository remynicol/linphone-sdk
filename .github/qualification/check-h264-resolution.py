#!/usr/bin/env python3
"""Compare independently decoded MKV frames before and after append."""
import collections
import json
import pathlib
import subprocess
import sys
root=pathlib.Path(sys.argv[1])
def inspect(path):
    data=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_frames","-select_streams","v:0","-show_entries","frame=width,height,best_effort_timestamp_time","-of","json",str(path)],text=True))
    frames=data.get("frames",[])
    counts=collections.Counter((f["width"],f["height"]) for f in frames)
    print(path.name, "decoded frames",len(frames),"dimensions",dict(counts),flush=True)
    return counts
first=inspect(root/"reference-h264-resolution.mkv.first")
final=inspect(root/"reference-h264-resolution.mkv")
assert first, "first segment has no decodable pictures"
assert all(final[size]>=count for size,count in first.items()), "original resolution frames missing after append"
assert any(size not in first for size in final), "new resolution missing after append"
subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(root/"reference-h264-resolution.mkv"),"-map","0:v:0","-f","null","-"],check=True)
