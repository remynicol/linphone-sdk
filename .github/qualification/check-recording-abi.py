#!/usr/bin/env python3
"""Qualification only: compare public AudioStream layouts and exported symbols."""
import json
import pathlib
import shlex
import subprocess
import sys
import tempfile

root = pathlib.Path.cwd()
build = root / "build-recording"
baseline = "dde596165b4d1b914d1ca6e1a453a73b82332e25"
header = "mediastreamer2/include/mediastreamer2/mediastream.h"
fields = """ms playcard captcard soundread soundwrite dtmfgen dtmfgen_rtp baudot_generator baudot_detector plc ec volsend volrecv vad local_mixer local_player local_player_resampler read_decoder write_encoder read_resampler write_resampler mic_equalizer spk_equalizer dummy recv_tee recorder_mixer recorder outbound_mixer noise_suppressor av_recorder av_player flowcontrol rtp_io_session vaddtx recorder_file el_type eq_loc features sample_rate nchannels videostream audio_route play_dtmfs use_ec force_software_ec use_gc use_agc use_ns mic_eq_active spk_eq_active use_ng is_ec_delay_set disable_record_on_mute last_mic_gain_level_db participants_volumes mixer_to_client_extension_id client_to_mixer_extension_id is_speaking_cb is_speaking_user_pointer is_muted_cb is_muted_user_pointer active_speaker_cb active_speaker_user_pointer uint32_dummy active_speaker_ssrc audio_route_changed_cb audio_route_changed_cb_user_data bundled_recv_branches""".replace("uint32_dummy ", "").split()
entries = json.loads((build / "compile_commands.json").read_text())
entry = next(e for e in entries if e["file"].endswith("/mediastreamer2/src/voip/audiostream.c"))
args = entry.get("arguments") or shlex.split(entry["command"])
# Drop compiler launcher, object output, source, and dependency options.
if pathlib.Path(args[0]).name == "ccache":
    args = args[1:]
filtered = [args[0]]
i = 1
while i < len(args):
    a = args[i]
    if a in ("-o", "-MF", "-MT", "-MQ"):
        i += 2
        continue
    if a in ("-c", "-MD", "-MMD", "-MP") or a == entry["file"] or a.endswith("/voip/audiostream.c"):
        i += 1
        continue
    filtered.append(a)
    i += 1

with tempfile.TemporaryDirectory() as tmp:
    temp = pathlib.Path(tmp)
    overlay = temp / "old" / "mediastreamer2"
    overlay.mkdir(parents=True)
    (overlay / "mediastream.h").write_bytes(subprocess.check_output(["git", "show", f"{baseline}:{header}"]))
    source = temp / "probe.c"
    source.write_text('#include <stdio.h>\n#include <stddef.h>\n#include "mediastreamer2/mediastream.h"\nint main(void) {\n'
                      'printf("size %zu\\n", sizeof(AudioStream));\n'
                      'printf("align %zu\\n", (size_t)__alignof__(AudioStream));\n' +
                      ''.join(f'printf("{f} %zu %zu\\n", offsetof(AudioStream, {f}), sizeof(((AudioStream*)0)->{f}));\n' for f in fields) +
                      'return 0;\n}\n')
    results = {}
    for kind in ("old", "new"):
        binary = temp / kind if kind == "new" else temp / "old-probe"
        options = [filtered[0]]
        if kind == "old":
            options += ["-I", str(temp / "old")]
        options += filtered[1:] + [str(source), "-o", str(binary)]
        subprocess.run(options, cwd=entry["directory"], check=True)
        results[kind] = dict(line.split(" ", 1) for line in subprocess.check_output([str(binary)], text=True).splitlines())
    print(json.dumps(results, indent=2))
    changes = {f: (results["old"][f], results["new"][f]) for f in fields + ["align"] if results["old"][f] != results["new"][f]}
    print("Existing member layout differences:", changes)
    print("Old/new sizeof(AudioStream):", results["old"]["size"], results["new"]["size"])
    if changes:
        sys.exit("Existing member layout or alignment changed")

libraries = sorted({p.resolve() for p in build.rglob("libmediastreamer2.so*") if p.is_file()})
if not libraries:
    sys.exit("No built shared mediastreamer2 library")
lib = libraries[0]
symbols = {line.split()[-1].split("@")[0] for line in subprocess.check_output(["nm", "-D", "--defined-only", str(lib)], text=True).splitlines() if line.split()}
required = """audio_stream_new audio_stream_stop audio_stream_set_mixed_record_file audio_stream_mixed_record_start audio_stream_mixed_record_stop audio_stream_link_video audio_stream_unlink_video audio_stream_enable_separate_recording_channels audio_stream_separate_recording_channels_enabled audio_stream_link_video_with_status""".split()
missing = set(required) - symbols
print("Library:", lib)
print("Required exported symbols:", required)
print("Missing symbols:", sorted(missing))
if missing:
    sys.exit("Missing recording API symbols")
print("Existing member layout and selected exports verified. Size growth remains an ABI policy question; not a full binary-compatibility guarantee.")
