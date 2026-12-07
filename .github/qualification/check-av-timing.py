#!/usr/bin/env python3
"""Check muxed AV packet timeline coverage; this is not a lip-sync measurement."""
import json
import pathlib
import subprocess
import sys

def inspect(path):
    data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_packets", "-of", "json", str(path)], text=True))
    streams = {s["codec_type"]: s for s in data["streams"] if s["codec_type"] in ("audio", "video")}
    assert set(streams) == {"audio", "video"}, streams.keys()
    assert streams["audio"]["channels"] == 2, streams["audio"]
    assert streams["audio"]["codec_name"] == "opus", streams["audio"]
    assert streams["video"]["codec_name"] == ("h264" if "h264" in path.name else "vp8"), streams["video"]
    spans = {}
    for kind, stream in streams.items():
        packets = [p for p in data["packets"] if p["stream_index"] == stream["index"] and "pts_time" in p]
        assert packets, (path, kind, "missing timestamped packets")
        times = [float(p["pts_time"]) for p in packets]
        ordered = sorted(times)
        start = ordered[0]
        end = max(float(p["pts_time"]) + float(p.get("duration_time", 0)) for p in packets)
        max_gap = max(b-a for a,b in zip(ordered, ordered[1:]))
        spans[kind] = (start, end)
        print(path.name, kind, "packets", len(times), "start", start, "end", end, "max gap", max_gap, flush=True)
        assert 27.0 <= end-start <= 34.0, (kind, "duration", end-start)
        assert max_gap <= (0.65 if kind == "audio" else 1.5), (kind, "packet gap", max_gap)
        if kind == "audio":
            assert all(b >= a for a,b in zip(times,times[1:])), "Non-monotonic audio timestamps"
        if kind == "video":
            keys = [float(p["pts_time"]) for p in packets if "K" in p.get("flags","")]
            assert keys and any(t < start+3 for t in keys) and any(t > start+15 for t in keys), ("keyframes", keys)
    a, v = spans["audio"], spans["video"]
    print("AV endpoint skew:", abs(a[0]-v[0]), abs(a[1]-v[1]), flush=True)
    assert abs(a[0]-v[0]) <= 1.0, "Excessive initial track skew"
    assert abs(a[1]-v[1]) <= 1.0, "Excessive final track skew"

root = pathlib.Path(sys.argv[1])
for codec in ("vp8", "h264"):
    p = root / f"qualification-av-{codec}.mkv"
    assert p.is_file(), p
    inspect(p)
