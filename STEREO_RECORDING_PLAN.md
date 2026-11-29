# Stereo call recording — project plan

## Objective
Add an optional local call recording mode with local audio on the left channel and remote audio on the right, using the existing MKV/Opus container by default. Keep the existing automatic recording behavior and SIP media negotiation unchanged. Android ARM64 and Windows x64 are the initial targets. Local transcription is a later phase.

## Pinned baseline (2026-11-29)
| Repository | Upstream maintenance branch | Baseline commit |
|---|---|---|
| linphone-sdk | release/5.5 | dde596165b4d1b914d1ca6e1a453a73b82332e25 |
| linphone-android | release/6.2 (6.2.11) | bab0982989a1b70ac01f48ed0bed76f02b9b0f04 |
| linphone-desktop | release/6.2 | 4a7ed6df0ab77fe8b4fc54cd606378624b5f67be |

All forks are under remynicol, with development branch feature/stereo-recording. Desktop pins the exact SDK baseline above; Android declares SDK 5.5.+. Compatibility is not yet demonstrated by a build. Never modify upstream-tracking branches.

## Phase 1 — baseline compilation (before patch)
- Inspect upstream CI and dependency requirements for the pinned revisions.
- Build the unmodified SDK Android ARM64 and link the Android app against that exact SDK (not a downloaded Maven artifact).
- Build Desktop Windows x64 with its exact pinned SDK; verify dependency accessibility.
- Produce installable APK and Windows package; use a test signing key for Android, with a durable signing strategy later. No keys or SIP credentials in Git.
- Verify installation, incoming/outgoing SIP calls and automatic mono recording.

## Phase 2 — SDK implementation
- Examine audiostream.c setup/link/unlink and lifetime handling; the existing recorder mixer has separate WAV and AV recorder output pins.
- Evaluate MSChannelAdapter's two-input mode, its initialization convention, synchronization and silence handling. Do not assume it is production-ready.
- Preserve both recording paths using a tee if appropriate; isolate stereo settings from live call media and validate Opus configuration, channel metadata and fallback behavior.
- Proposed opt-in runtime setting [sound] recording_separate_channels=1 (not an existing setting). Default remains unchanged. Define behavior for non-mono input and unsupported codecs; avoid silent loss of separation.
- Automated tests: distinct signals on both channels, simultaneous speech, silence, synchronization, pause/resume, start/stop, format and regression of mono mode.
- Validate on Android and Windows with consenting test participants. Only then consider UI options and transcription.

## Current status
Branches created; no build or functional patch yet. CI permissions, signing, SDK toolchain and dependency availability still need verification.
