# ADR-010: OmniVoice runtime isolation and pinned synthesis stack

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Strategic Architect; isolated `.venv-audio` approved in the workflow plan, evidence recorded 2026-11-27

## Context
ADR-004 originally kept the OmniVoice environment gate OPEN: cached weights were complete, but `omnivoice` was not installed and the base env had `transformers 4.57.6` while `config.json`
records `transformers_version: 5.3.0`. Verified from https://pypi.org/pypi/omnivoice/json: `omnivoice 0.2.1`, `requires-python >=3.10`, deps `torch>=2.4`, `torchaudio>=2.4`,
**`transformers>=5.3.0`** (same requirement in https://raw.githubusercontent.com/k2-fsa/OmniVoice/master/pyproject.toml). Upstream README https://github.com/k2-fsa/OmniVoice
recommends a fresh venv; no custom transformers fork/branch is needed. The real API is `OmniVoice.from_pretrained(...)` — top-level `omnivoice` exports no `from_pretrained`, which
was a defect in the original adapter. `generate()` takes `language` and returns a list of numpy arrays at `model.sampling_rate` (24 kHz here). Slovak ID is `sk` per
https://raw.githubusercontent.com/k2-fsa/OmniVoice/master/omnivoice/utils/lang_map.py (`"slovak": "sk"`) and `docs/languages.md` row 521 (`| 521 | Slovak | sk | slk | 2478.46 |`);
`slk` would silently fall back to language-agnostic mode. Transformers 5.3 is genuinely required: `HiggsAudioV2TokenizerModel` landed in v5.3
(https://github.com/huggingface/transformers/releases/tag/v5.3.0); with 4.57.6 the cached tokenizer (`extra_special_tokens` is a list) raises `AttributeError: 'list' object has no
attribute 'keys'`, while v5.3 accepts list/dict. Python 3.13 + CUDA 12.8 satisfy declared constraints (installed torch 2.11.0+cu128 / torchaudio 2.11.0+cu128).

Upgrading the base env is unsafe: `transformers 4.57.6` requires `huggingface-hub<1.0` (installed 0.36.2), v5.3 requires `>=1.3.0,<2.0` (major Hub bump); `docling-ibm-models
3.13.2` and `docling-slim 2.92.0` forbid transformers 5.0.*–5.3.*; `uvo-preprocessor 0.1.0` pins 4.56.1; `unsloth`/`unsloth_zoo` 2026.7.2 have conflicting ranges (`pip check`
already reports unsloth vs torch 2.11).

## Decision
Use an opt-in `.venv-audio` created with `python3 -m venv --system-site-packages .venv-audio`; install pinned `omnivoice==0.2.1`, `transformers==5.3.0`, `huggingface_hub>=1.3,<2`
into it and reuse system torch/torchaudio 2.11 cu128, numpy, scipy, soundfile and accelerate. The setup script must print `VIRTUAL_ENV`, refuse to run in the base env, and assert
`transformers.__version__ == "5.3.0"` before synthesis. Adapters keep lazy imports and call `OmniVoice.from_pretrained(local_snapshot, device_map="cuda:0", dtype=torch.float16,
local_files_only=True)`, then `model.generate(text, language="sk", ref_audio=..., ref_text=..., instruct=..., num_step=32)`; output rate comes from `model.sampling_rate`. No
runtime downloads; exact pins belong in docs and the `[audio-gpu]` extra.

## Consequences
**Positive:** real Slovak GPU synthesis path; base env untouched; offline HF cache reused.
**Negative / trade-offs:** a second environment to maintain; pin drift must be guarded by version asserts.
**Risks:** diffusion-output nondeterminism; VRAM pressure; short-clip quality without reference audio has not been judged by a human; CC-BY-NC weights (personal/educational use already confirmed by the user) must never be redistributed.

## Alternatives Rejected
- **In-place base-env upgrade:** breaks docling/uvo constraints and forces a Hub major bump.
- **Patching transformers 4.x:** unsupported architecture/tokenizer format; maintenance trap.
- **Fully isolated venv with torch reinstall:** duplicates multi-GB wheels without benefit since the CUDA stack already matches.
- **Cloud TTS:** violates the offline requirement.

## Validation Status
Verified in `.venv-audio` on 2026-11-27: `omnivoice 0.2.1`, `transformers 5.3.0`, `huggingface-hub 1.33.0`, `torch 2.11.0+cu128`, `torchaudio 2.11.0+cu128`, CUDA available (1 device). Base env unchanged: `transformers 4.57.6`, `huggingface-hub 0.36.2`, `omnivoice` absent. Structural PASS remains: PyPI metadata, upstream API, token ID `sk`, config version, dependency conflict scan.

RED → GREEN evidence (2026-11-27): RED in the base env failed with `AudioEngineError: omnivoice backend exposes no from_pretrained() loader: engine 'omni_voice'` (module-level `from_pretrained` does not exist). After switching to `OmniVoice.from_pretrained` + `generate(language="sk", ...)` and `model.sampling_rate`, GREEN `QUINCY_RUN_REAL_TTS=1 .venv-audio/bin/python -m pytest tests/test_audio_real_smoke.py -q -m real_tts` → `2 passed, 2 warnings` (SWIG `DeprecationWarning`s only; initially `1 passed, 1 skipped` while the Piper bundle was pending). Clip `omni_voice_sk.snd`: 128,000 B, 4.000 s, RMS 0.062371, SHA-256 `8f50dc028d7ebe58adf17f7c97b8c2f163ab222c57a452f956140d40f7bfb547`, `ClipReview.state=NESCHVÁLENÉ`; peak `nvidia-smi memory.used` ~3750–4123 MiB. Full record: `docs/audio-gate-evidence.md`.

Consequence for ADR-004: the OmniVoice environment/API gate is **CLOSED** (software only). Not established by this evidence: no human listened to the clip, so pronunciation/quality has **not** been judged and the clip must not enter a content set; diffusion output is nondeterministic (no byte-for-byte comparisons across runs); a ~4 s clip without reference audio is not representative of long-form quality. `HARDWARE_VALIDATION_PENDING`: GPU behaviour on other machines and robot playback of generated audio.
