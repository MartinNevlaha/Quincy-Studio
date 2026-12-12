> Historical evidence. The current Lili setup is in [the distribution guide](../distribution.md).

# ADR-004: Audio pipeline — local GPU TTS with CPU fallback, headerless `.snd` only

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
`README.md:45` and `decodesnd.py:7-14` define `.snd` as headerless 16-bit signed LE PCM, 16 kHz mono. Although 572 `.mp3` files exist on the SD copies, `grep` across all `.ias` files found zero `.mp3` references — all program audio is `.snd`. Observed files reach 19,857,824 bytes (~10.3 min at 32 kB/s). The user has explicitly permitted use of their GPU for local speech synthesis, while the robot-facing artifact must remain offline. Verified environment: NVIDIA RTX 4070 SUPER (12,282 MiB VRAM, driver 580.196.07, `nvidia-smi` works), Python 3.13 with numpy/soundfile/ffmpeg; Piper, eSpeak and PyInstaller are **not** installed. The local HF cache already holds `k2-fsa/OmniVoice`, `kinit/whisper-large-v3-turbo-sk`, `myshell-ai/OpenVoiceV2`, `nvidia/bigvgan_v2_22khz_80band_256x` and other models.
Verified from sources: OmniVoice lists **Slovak** (`sk` / ISO `slk`, 2478.46 h, row 521 of `docs/languages.md`), 0.6B params, diffusion-LM zero-shot TTS, 24 kHz output, RTF ~0.025; code Apache-2.0, **pretrained weights CC-BY-NC**. `rhasspy/piper-voices` provides `sk_SK/lili-medium` (MIT repo, 1 speaker, 22.05 kHz, confirmed via HF and sherpa-onnx).

## Decision
Generate Slovak voice assets locally, offline at runtime:
- **Primary engine:** `k2-fsa/OmniVoice` on `cuda:0` with float16, weights from the local HF cache; generate at 24 kHz then resample to 16 kHz for `.snd`. Cap VRAM use on the 12 GB card.
- **Fallback engine:** `vits-piper-sk_SK-lili-medium` (Piper / sherpa-onnx) on CPU for machines without a GPU. `supertonic-3-sk` remains a secondary option pending verification.
- **STT (authoring-time only):** cached Slovak Whisper (`kinit/whisper-large-v3-turbo-sk`); `.stratus.json:22` names `matoog/whisper-large-v3-turbo-sk-ct2`, which is **not** in the cache — resolve the mismatch before coding.
- Normalize every voice asset to headerless 16 kHz / 16-bit LE / mono `.snd` via `wave` or ffmpeg. **Mandatory human listening review before any `.snd` ships.**
- Treat the OmniVoice CC-BY-NC restriction as a licensing constraint (see ADR-007); do not assume commercial redistribution rights.

## Consequences
**Positive:** high-quality Slovak TTS on existing hardware, fast enough for bulk generation; fully offline; CPU fallback widens deployment; review gate protects pronunciation.
**Negative / trade-offs:** model install/checksum work needed (PyTorch, `omnivoice`, sherpa-onnx); 24 kHz→16 kHz resampling; CC-BY-NC may block commercial use; human review is a real time cost; STT does not affect the robot.

## Alternatives Rejected
- **`facebook/mms-tts-slk`:** **does not exist** — HF discussion `facebook/mms-tts#9` confirms no Slovak checkpoint despite the paper; rejected.
- **`myshell-ai/OpenVoiceV2` as base TTS:** voice cloning / style-transfer model, not a standalone Slovak text-to-speech base; requires a reference voice. Not relied upon unless separately verified.
- **Piper/eSpeak as primary engine:** weaker quality than GPU OmniVoice; Piper retained as CPU fallback only.
- **Cloud TTS/STT:** violates offline requirement and adds data egress.
- **mp3 / compressed codecs:** never referenced by `.ias`; playback cannot be assumed.
- **Automatic TTS with no human review:** unacceptable pronunciation risk for educational content.

## Validation Status
Verified offline: Slovak support and licence from OmniVoice model card + `docs/languages.md`; missing MMS Slovak checkpoint from HF discussion #9; Piper voice licence/sample rate from HF + sherpa-onnx; local GPU/cache/tool availability from `nvidia-smi`, `ls` and `python3`. The STT model-ID mismatch in `.stratus.json` is **resolved** (tooling artifact per `AGENTS.md`; product uses the cached `kinit/whisper-large-v3-turbo-sk`).

**Gate closure after Task 4 (2026-11-27 — real synthesis executed; supersedes the earlier scaffolding-only note).** Both blocking **software** gates are now **CLOSED** with recorded evidence. The human listening gate is **OPEN** and robot playback remains `HARDWARE_VALIDATION_PENDING`. Full audit record: `docs/audio-gate-evidence.md`.

- **OmniVoice environment/API gate — CLOSED.** Opt-in `.venv-audio` verified with `omnivoice 0.2.1`, `transformers 5.3.0`, `huggingface-hub 1.33.0`, `torch 2.11.0+cu128`, `torchaudio 2.11.0+cu128`, CUDA device count 1; base env unchanged (`transformers 4.57.6`, `omnivoice` absent). RED was `AudioEngineError: omnivoice backend exposes no from_pretrained() loader: engine 'omni_voice'`; the adapter now uses `OmniVoice.from_pretrained(..., device_map="cuda:0", dtype=torch.float16, local_files_only=True)` and `generate(language="sk", ...)`, with the rate from `model.sampling_rate`. GREEN command `QUINCY_RUN_REAL_TTS=1 .venv-audio/bin/python -m pytest tests/test_audio_real_smoke.py -q -m real_tts` → `2 passed, 2 warnings` (SWIG `DeprecationWarning`s only). Generated clip: 128,000 B, 4.000 s, RMS 0.062371, SHA-256 `8f50dc028d7ebe58adf17f7c97b8c2f163ab222c57a452f956140d40f7bfb547`, state `NESCHVÁLENÉ`; peak VRAM ~3750–4123 MiB.
- **Core suite unaffected:** `python3 -m pytest tests/ -q` → `396 passed, 6 skipped` (4 pre-existing GUI/optional skips + 2 opt-in `real_tts` skips). No GPU, models or downloads in the default path.

**What these results do NOT establish:** no human has listened to the clips, so pronunciation/voice quality has **not** been judged; both clips remain `NESCHVÁLENÉ` and may not enter a content set. Diffusion output is nondeterministic and short (~4 s) clips have no reference audio; do not byte-compare across runs or infer quality from RMS. OmniVoice weights are CC-BY-NC and must not be redistributed.

Pre-coding gate results, retained for the record (2026-11-27, read-only): OmniVoice main `model.safetensors` 2,450,344,112 B with 313 tensor headers, `expected bytes == actual bytes`, blob SHA-256 equals its HF blob name — PASS; `audio_tokenizer/model.safetensors` 805,665,628 B present. At that time the environment was NOT ready (`import omnivoice` → `ModuleNotFoundError`; `transformers 4.57.6` vs config `transformers_version: 5.3.0`) and the Piper voice was not cached — both are the gates closed above. The `.stratus.json` STT model-ID mismatch is a tooling artifact (see ADR-004 Validation Status above).

`HARDWARE_VALIDATION_PENDING`: (1) maximum playable `.snd` duration/size on the real robot; (2) that generated TTS audio is accepted and sounds correct through the device speaker; (3) that mp3 is genuinely unsupported (do not rely on it regardless).
