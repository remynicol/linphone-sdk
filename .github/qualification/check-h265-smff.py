#!/usr/bin/env python3
"""Generate actual HEVC RTP payload fixtures and verify recorded HEVC decoding."""
import pathlib
import re
import struct
import subprocess
import sys
import zlib

root = pathlib.Path(sys.argv[2])
def naltype(n): return (n[0] >> 1) & 63

def packetize(nals):
    # Exercise AP (aggregation packets) and FU (fragmentation units).
    out = []
    i = 0
    while i < len(nals):
        n = nals[i]
        if naltype(n) in (32,33,34):
            sets = []
            while i < len(nals) and naltype(nals[i]) in (32,33,34):
                sets.append(nals[i]); i += 1
            ap = bytes([(sets[0][0] & 0x81) | 96, sets[0][1]]) + b"".join(struct.pack(">H",len(x))+x for x in sets)
            assert len(ap) < 1200
            out.append(ap)
            continue
        if len(n) <= 900:
            out.append(n)
        else:
            body = n[2:]
            chunks = [body[j:j+897] for j in range(0,len(body),897)]
            for j, part in enumerate(chunks):
                fu = bytes([(n[0] & 0x81) | 98,n[1],naltype(n) | (128 if j == 0 else 0) | (64 if j == len(chunks)-1 else 0)])
                out.append(fu+part)
        i += 1
    return out

def generate():
    root.mkdir(parents=True,exist_ok=True)
    for i,source in enumerate(("testsrc2=size=160x120:rate=10","smptebars=size=160x120:rate=10"),1):
        raw = root / f"h265-original-{i}.hevc"
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",source,"-frames:v","10","-pix_fmt","yuv420p","-c:v","libx265","-x265-params","pools=1:frame-threads=1:keyint=10:min-keyint=10:bframes=0:repeat-headers=1:aud=1:log-level=error","-f","hevc",str(raw)],check=True)
        nals = [n for n in re.split(b"\x00\x00(?:\x00)?\x01",raw.read_bytes()) if n]
        groups = []
        for n in nals:
            if naltype(n) == 35 or not groups:
                groups.append([])
            groups[-1].append(n)
        assert len(groups) == 10, len(groups)
        rows = []
        for j,group in enumerate(groups):
            packets = packetize(group)
            for k,p in enumerate(packets):
                rows.append(f"{90000*i+9000*j} {int(k==len(packets)-1)} {p.hex()}\n")
        (root/f"h265-fixture-{i}.txt").write_text("".join(rows))
        print("Generated", i, len(groups), "frames,",len(rows),"RTP packets",flush=True)

def read_video(path):
    data = path.read_bytes()
    magic,version,metadata,start = struct.unpack_from(">4sIII",data)
    assert magic == b"SMFF" and version == 0 and 16<=start<=metadata<=len(data)
    meta = zlib.decompress(data[metadata:])
    offset=0
    found=None
    while offset<len(meta):
        codec,kind,channels,tid,unused,rate,count=struct.unpack_from(">16sBBBBII",meta,offset)
        offset+=28
        records=[]
        for _ in range(count):
            ts,pos,size=struct.unpack_from(">III",meta,offset); offset+=12
            assert size>0 and start+pos+size<=metadata
            records.append((ts,data[start+pos:start+pos+size]))
        if codec.split(b"\0")[0].lower()==b"h265":
            assert rate==90000 and found is None
            found=records
    assert found, "No HEVC records"
    return found

def digest_frames(path):
    out=subprocess.check_output(["ffmpeg","-v","error","-xerror","-err_detect","explode","-f","hevc","-i",str(path),"-f","framemd5","-"],text=True)
    return [l.rsplit(",",1)[-1].strip() for l in out.splitlines() if l and not l.startswith("#")]

def verify():
    first=read_video(root/"qualification-h265.smff.first")
    final=read_video(root/"qualification-h265.smff")
    assert final[:len(first)]==first, "First segment was altered"
    appended=final[len(first):]
    for i,records in enumerate((first,appended),1):
        types=[naltype(n) for _,n in records]
        first_irap=next(k for k,t in enumerate(types) if 16<=t<=21)
        assert set((32,33,34)).issubset(types[:first_irap])
        assert all(t>=32 for t in types[:first_irap])
        assert records[first_irap][0]==records[0][0]
        assert all(a[0]<=b[0] for a,b in zip(records,records[1:])), "Non-monotonic timestamps"
        raw=root/f"h265-recorded-{i}.hevc"
        raw.write_bytes(b"".join(b"\x00\x00\x00\x01"+n for _,n in records))
        expected=digest_frames(root/f"h265-original-{i}.hevc")
        actual=digest_frames(raw)
        assert len(actual)==len(expected)==10,(len(actual),len(expected))
        assert actual==expected,"Decoded picture content changed"
        print(f"HEVC segment {i}: {len(records)} NALs, {len(actual)} identical decoded frames",flush=True)
    print("Both independent segments decode correctly; original records preserved exactly.",flush=True)

if sys.argv[1]=="generate": generate()
elif sys.argv[1]=="verify": verify()
else: raise SystemExit("unknown mode")
