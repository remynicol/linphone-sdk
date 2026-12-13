import array
import json
import pathlib
import subprocess
import sys
import math

folder = pathlib.Path(sys.argv[1])
variant = sys.argv[2]

def read(name, channels):
    f = folder / (name + ".mkv")
    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
        "stream=channels", "-of", "json", str(f)
    ], text=True))
    assert metadata["streams"][0]["channels"] == channels, metadata
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(f), "-map", "0:a:0", "-ar",
        "16000", "-f", "s16le", "-"
    ])
    values = array.array("h")
    values.frombytes(raw)
    if sys.byteorder != "little":
        values.byteswap()
    assert len(values) >= channels * 16000, (f, len(values))
    return [values[i::channels] for i in range(channels)]

def power(signal, frequency):
    delta = 2 * math.pi * frequency / 16000
    cross_s = sum(v * math.sin(delta * i) for i, v in enumerate(signal))
    cross_c = sum(v * math.cos(delta * i) for i, v in enumerate(signal))
    return (cross_s**2 + cross_c**2) / len(signal)**2

if variant == "recorder":
    (mono,) = read("indicator", 1)
    assert sum(abs(v) for v in mono) / len(mono) > 5, "decoded mono is silent"
    print("APP_INDICATOR_MONO_DECODABLE frames=%d" % len(mono))
else:
    (mono,) = read("mono", 1)
    assert sum(abs(v) for v in mono) / len(mono) > 5, "decoded mono baseline is silent"
    left, right = read("stereo", 2)
    result = {
        "left_440": power(left, 440), "left_1000": power(left, 1000),
        "right_440": power(right, 440), "right_1000": power(right, 1000),
    }
    print(json.dumps(result, sort_keys=True))
    assert min(result["left_440"], result["right_1000"]) > 100, result
    assert result["left_440"] > 4 * result["left_1000"], result
    assert result["right_1000"] > 4 * result["right_440"], result
    print("APP_STEREO_SEPARATION_OK local_left=440 remote_right=1000")
