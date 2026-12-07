#!/usr/bin/env python3
"""Report every AV timing metric and gap before returning qualification status."""
import json
import pathlib
import subprocess
import sys

failures = []
def check(condition, *details):
    if not condition:
        failures.append(details)
        print("FAIL:", *details, flush=True)

def inspect(path):
    data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_packets", "-of", "json", str(path)], text=True))
    streams = {s["codec_type"]: s for s in data["streams"] if s["codec_type"] in ("audio", "video")}
    if set(streams) != {"audio", "video"}:
        check(False, path.name, "missing tracks", list(streams))
        return
    check(streams["audio"]["channels"] == (1 if "mono" in path.name else 2), path.name, "channels", streams["audio"]["channels"])
    check(streams["audio"]["codec_name"] == "opus", path.name, "audio codec")
    check(streams["video"]["codec_name"] == ("h264" if "h264" in path.name else "vp8"), path.name, "video codec")
    spans = {}
    for kind, stream in streams.items():
        packets = [p for p in data["packets"] if p["stream_index"] == stream["index"] and "pts_time" in p]
        if not packets:
            check(False, path.name, kind, "missing timestamped packets")
            continue
        times = [float(p["pts_time"]) for p in packets]
        ordered = sorted(times)
        start = ordered[0]
        end = max(float(p["pts_time"]) + float(p.get("duration_time", 0)) for p in packets)
        gaps = sorted(((b-a,a,b) for a,b in zip(ordered, ordered[1:])), reverse=True)
        max_gap = gaps[0][0] if gaps else 0
        spans[kind] = (start, end)
        print(path.name, kind, "packets", len(times), "start", start, "end", end, "max gap", max_gap, flush=True)
        print("Largest gaps (duration, from, to):", gaps[:8], flush=True)
        print("Gaps > 0.25 s:", [g for g in gaps if g[0]>0.25], flush=True)
        check(27.0 <= end-start <= 34.0, path.name, kind, "duration", end-start)
        check(max_gap <= (0.65 if kind == "audio" else 1.5), path.name, kind, "packet gap", max_gap)
        if kind == "audio":
            check(all(b >= a for a,b in zip(times,times[1:])), path.name, "non-monotonic audio timestamps")
        else:
            keys = [float(p["pts_time"]) for p in packets if "K" in p.get("flags","")]
            print("Video keyframe timestamps:", keys, flush=True)
            check(keys and any(t < start+3 for t in keys) and any(t > start+15 for t in keys), path.name, "keyframes across segments", keys)
    if set(spans) == {"audio", "video"}:
        a, v = spans["audio"], spans["video"]
        print("AV endpoint skew:", abs(a[0]-v[0]), abs(a[1]-v[1]), flush=True)
        check(abs(a[0]-v[0]) <= 1.0, path.name, "initial track skew", abs(a[0]-v[0]))
        check(abs(a[1]-v[1]) <= 1.0, path.name, "final track skew", abs(a[1]-v[1]))

root = pathlib.Path(sys.argv[1])
for codec in ("vp8", "vp8-mono"):
    p = root / f"qualification-av-{codec}.mkv"
    if not p.is_file():
        check(False, str(p), "missing recording")
        continue
    try:
        inspect(p)
    except Exception as e:
        check(False, p.name, str(e))
print("Total timing checks failed:",len(failures),flush=True)
sys.exit(1 if failures else 0)
