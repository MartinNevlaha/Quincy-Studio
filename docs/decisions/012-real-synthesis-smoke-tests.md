# ADR-012: Opt-in real synthesis smoke tests as gate evidence

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Strategic Architect; opt-in smoke-test design approved in the workflow, evidence recorded 2026-11-27

## Context
Task 4 of `spec-quincy-studio-sk` delivered adapter scaffolding plus mocked/adversarial tests only; no real Slovak audio was synthesized. ADR-004 and design §6 therefore left the
OmniVoice environment gate and the Piper licence/model gate OPEN and blocking. The existing mocks encoded the wrong OmniVoice contract (`omnivoice.from_pretrained`,
`voice=`/`sample_rate=` kwargs, `model.onnx`) and could not detect any of the real integration failures. At the same time, the core suite must remain free of GPU, ML downloads and
heavyweight imports (import-boundary test), so a real synthesis test cannot become a default test.

## Decision
Add `tests/test_audio_real_smoke.py` with a `real_tts` marker, skipped unless `QUINCY_RUN_REAL_TTS=1`; configure pytest to exclude it by default. Write it RED first: each engine
must synthesize a Slovak sentence containing diacritics (e.g. `Žltý vrabec, červená jahoda a šťastné deti v ôsmich kuchyniach.`) into a file whose byte length is even and
non-trivial, which reads back as 16 kHz / mono / PCM 16-bit (headerless `.snd`), and whose RMS is clearly above silence. The OmniVoice case runs only inside `.venv-audio`
(ADR-010), asserts `language="sk"` and `model.sampling_rate`-derived input, and uses `num_step=32`, `position_temperature=0`, `class_temperature=0`; the Piper case reads
`QUINCY_PIPER_MODEL_DIR` (ADR-011). Each test records engine/model versions, artifact SHA-256 and peak `nvidia-smi` VRAM. A generated clip enters `ClipReview` as `NESCHVALENE` and
needs a human listener (`POCUVANE` → `SCHVALENE`) before it can join a content set. No test imports heavy backends outside its own opt-in path.

## Consequences
**Positive:** executable, reproducible evidence closes the software gates; core tests stay fast and hardware-free; review gate remains intact.
**Negative / trade-offs:** opt-in tests can rot unless run in the release checklist; each run needs models/GPU.
**Risks:** nondeterministic diffusion output; VRAM pressure; byte-for-byte comparisons across runs are not valid unless determinism is proven; short-clip quality has not been judged by a human.

## Alternatives Rejected
- **Mocks only:** cannot close a gate that exists precisely because real synthesis was never executed.
- **Default GPU/network-dependent tests:** would break the import boundary and make CI depend on downloads and hardware.
- **Manual ad-hoc script with no test:** leaves no repeatable RED→GREEN evidence.

## Validation Status
RED → GREEN executed and recorded on 2026-11-27 (Task 4); this ADR is **Accepted**.

- **RED:** the opt-in smoke test written in Task 1 failed before the adapter fixes. OmniVoice:
  `AudioEngineError: omnivoice backend exposes no from_pretrained() loader: engine 'omni_voice'`
  (module-level `from_pretrained` does not exist; real API is `OmniVoice.from_pretrained`,
  `generate(language="sk", ...)`, rate from `model.sampling_rate`). Piper, before the
  bundle/path fix: `RuntimeError: Load model from .../model.onnx failed: Protobuf parsing failed.`
- **GREEN:** `QUINCY_RUN_REAL_TTS=1 .venv-audio/bin/python -m pytest tests/test_audio_real_smoke.py -q -m real_tts`
  → initially `1 passed, 1 skipped` (Piper bundle pending), then after both engines were fixed
  `2 passed, 2 warnings`; the warnings are SWIG `DeprecationWarning`s only. The Piper case was
  run with `QUINCY_PIPER_MODEL_DIR=models/piper/sk_SK-lili-medium`.
  Core suite without GPU/models: `python3 -m pytest tests/ -q` → `396 passed, 6 skipped`
  (4 pre-existing GUI/optional skips + 2 opt-in `real_tts` skips).
- **Artifacts (written to pytest `tmp_path`, not retained in the repo):** OmniVoice
  128,000 B / 4.000 s / RMS 0.062371 / SHA-256 `8f50dc028d7ebe58adf17f7c97b8c2f163ab222c57a452f956140d40f7bfb547` /
  peak `nvidia-smi memory.used` ~3750–4123 MiB; Piper 122,230 B / 3.820 s / RMS 0.169398 /
  SHA-256 `cfb83208d319d140991c5546efdd90df342c9ab4c65a06cf7dae815c38c1bd04` / CPU-only.
  Both `ClipReview.state=NESCHVÁLENÉ`. Full audit record:
  `docs/audio-gate-evidence.md`.

Consequence for ADR-004: both software gates are CLOSED. Not established here: no human listened to either clip, so pronunciation/quality has **not** been judged and neither clip may join a content set. Residual risks: diffusion nondeterminism (no byte-for-byte comparisons across runs), ~4 s clips without reference audio, VRAM pressure on other machines. `HARDWARE_VALIDATION_PENDING`: robot acceptance of generated `.snd` files and perceived voice quality through the device speaker.
