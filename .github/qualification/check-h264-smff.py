#!/usr/bin/env python3
"""Verify SMFF raw track records and exact first-segment preservation."""
import collections
import pathlib
import struct
import sys
import zlib

def tracks(path):
    data = path.read_bytes()
    magic, version, meta_offset, data_offset = struct.unpack_from(">4sIII", data)
    assert magic == b"SMFF" and version == 0
    assert 16 <= data_offset <= meta_offset <= len(data)
    meta = zlib.decompress(data[meta_offset:])
    offset = 0
    result = {}
    while offset < len(meta):
        codec, kind, channels, track_id, _, rate, count = struct.unpack_from(">16sBBBBII", meta, offset)
        offset += 28
        codec = codec.split(b"\0", 1)[0].decode().lower()
        records = []
        for _ in range(count):
            timestamp, pos, size = struct.unpack_from(">III", meta, offset)
            offset += 12
            assert size > 0 and data_offset + pos + size <= meta_offset
            records.append((timestamp, data[data_offset+pos:data_offset+pos+size]))
        assert codec not in result
        result[codec] = (channels, rate, records)
    assert offset == len(meta)
    return result

def start_is_idr(records):
    types = [payload[0] & 31 for _, payload in records]
    print("first NALs:", types[:12], "NAL counts:", dict(collections.Counter(types)), flush=True)
    first_idr = types.index(5)
    assert 7 in types[:first_idr] and 8 in types[:first_idr], "Missing SPS/PPS before IDR"
    assert not any(1 <= t <= 4 for t in types[:first_idr]), "Inter frame before IDR"
    assert records[first_idr][0] == records[0][0], "Parameter set timestamp differs from first IDR"

root = pathlib.Path(sys.argv[1])
errors = []
for mode in ("mono", "stereo"):
    for codec in ("pcmu", "opus"):
        p = root / f"diagnostic-{mode}-{codec}.smff"
        try:
            first, final = tracks(pathlib.Path(str(p)+".first")), tracks(p)
            assert set(first) == set(final) == {"h264", "opus"}
            for track in ("h264", "opus"):
                c1, rate1, old = first[track]
                c2, rate2, new = final[track]
                assert (c1, rate1) == (c2, rate2)
                assert old and len(new) > len(old), (track, len(old), len(new))
                assert new[:len(old)] == old, "Original segment altered"
                print(p.name, track, "first", len(old), "appended", len(new)-len(old), flush=True)
                if track == "h264":
                    assert rate1 == 90000
                    start_is_idr(old)
                    start_is_idr(new[len(old):])
                else:
                    assert c1 == (1 if mode == "mono" else 2) and rate1 == 48000
        except Exception as exc:
            errors.append((p.name, repr(exc)))
            print("FAIL:", p.name, repr(exc), flush=True)
print("Failed files:", errors, flush=True)
sys.exit(bool(errors))
