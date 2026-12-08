#!/usr/bin/env python3
"""Audit the retained recordings without rebuilding or invoking Linphone."""
import array
import collections
import json
import math
import pathlib
import subprocess
import sys

root=pathlib.Path(sys.argv[1])
stereo=sys.argv[2]=="candidate-stereo"
first=next(root.rglob("reference-h264-resolution.mkv.first"))
final=next(root.rglob("reference-h264-resolution.mkv"))
def probe(path):
    return json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_packets","-show_data_hash","sha256","-of","json",str(path)],text=True))
def pcm(path):
    raw=subprocess.check_output(["ffmpeg","-v","error","-xerror","-i",str(path),"-map","0:a:0","-c:a","pcm_s16le","-f","s16le","-"])
    samples=array.array("h")
    samples.frombytes(raw)
    if sys.byteorder!="little": samples.byteswap()
    return samples
a,b=probe(first),probe(final)
channels=2 if stereo else 1
for kind in ("audio","video"):
    x=next(s for s in a["streams"] if s["codec_type"]==kind)
    y=next(s for s in b["streams"] if s["codec_type"]==kind)
    old=[p["data_hash"] for p in a["packets"] if p["stream_index"]==x["index"]]
    new=[p["data_hash"] for p in b["packets"] if p["stream_index"]==y["index"]]
    print(kind,"original packets",len(old),"final packets",len(new),"preserved prefix",new[:len(old)]==old,flush=True)
    assert old and len(new)>len(old)
    assert new[:len(old)]==old,kind+" original compressed packet payloads changed"
    if kind=="audio":
        assert x["channels"]==y["channels"]==channels
        assert int(x["sample_rate"])==int(y["sample_rate"])==48000
before,after=pcm(first),pcm(final)
n1=len(before)//channels
n2=len(after)//channels
print("Decoded audio duration seconds:",n1/48000,n2/48000,flush=True)
assert 2.5<=n1/48000<=4.5
assert 5.5<=n2/48000<=9
def power(samples,channel,start,frequency):
    # Use one second of decoded audio within each segment, away from edges.
    values=samples[start*channels+channel:(start+48000)*channels:channels]
    assert len(values)==48000
    re=sum(v*math.cos(2*math.pi*frequency*i/48000) for i,v in enumerate(values))
    im=sum(v*math.sin(2*math.pi*frequency*i/48000) for i,v in enumerate(values))
    return (re*re+im*im)/(len(values)**2)
for label,samples,start in (("initial file",before,24000),("final first segment",after,24000),("final second segment",after,n1+24000)):
    powers=[[power(samples,c,start,f) for f in (400,900)] for c in range(channels)]
    print(label,"400/900 Hz powers",powers,flush=True)
    if stereo:
        assert powers[0][0]>10000 and powers[1][1]>10000
        assert powers[0][0]>10*powers[0][1] and powers[1][1]>10*powers[1][0]
    else:
        assert min(powers[0])>10000
print("PASS: preserved compressed audio/video packets and independently decoded audio in both segments")
