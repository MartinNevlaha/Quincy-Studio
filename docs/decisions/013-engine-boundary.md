# ADR-013: Quincy AI Engine as a Qt-free core with a service boundary

**Status:** Proposed
**Implementation:** offline Python contract version 1
**Date:** 2026-12-09
**Deciders:** Strategic Architect; coordinator approval pending
**Related:** ADR-001 (desktop stack), ADR-009 (build order), `docs/plans/quincy-studio-roadmap.md` §4

## Context
The platform must serve two clients: Quincy Studio (PySide6, Python) and Quincy
Mobile (Flutter, Dart). The user's requirement (§6) is explicit: AI models and
application logic **must not be tied to PySide6**, and a local REST API for
PC↔mobile pairing is *optional*. Today `quincy_studio/authoring/service.py` is
already GUI-free, but there is no defined engine boundary, no contract, and no
mechanism for a non-Python client to use the logic. Flutter cannot import Python.

## Decision
The **Quincy AI Engine is a Qt-free Python core** exposing a small, versioned
**operation contract**, and a **thin service boundary** exposes that contract to
non-Python clients:

- The engine core (`authoring/` + `ai/` + a new `engine/` façade) imports **no
  PySide6** and is fully unit-testable without a display. Studio calls it directly.
- The contract is a small set of operations: `create_card`, `build_theme_pack`,
  `validate_drawing`, `synthesize`, `recognize_drawing`, `plan_lesson`, plus
  `.quincy` pack/unpack. Everything else is internal.
- **Mobile** either runs its own on-device models (baseline, offline) or talks to
  the engine over an **optional** local REST/JSON socket with secure device pairing.
  The service boundary is therefore **forced** by the mobile-over-LAN path, not
  decorative; it is not required for Studio.
- Heavy runtimes (torch/onnxruntime/PySide6) stay lazy, matching the existing GUI
  pattern; the engine core never loads them at import.

## Consequences
**Positive:** one logic surface for both clients; the core is testable without Qt or
a display; the expensive-to-change boundary is fixed early; Mobile and Studio share
`.quincy` packages; models train/serve independently of the UI.
**Negative / trade-offs:** a service boundary (serialization, versioning, pairing
security) is extra surface area; a non-Python client cannot reuse Python models
directly and needs them re-packaged for an on-device runtime (ONNX/TFLite).

## Alternatives Rejected
- **Logic inside the PySide6 app** — violates the user's §6 decoupling; Mobile could
  not use it at all.
- **Mobile imports Python via a sidecar interpreter** — heavy, fragile on Android,
  defeats on-device quantization; rejected.
- **Big-bang: build all clients and models together** — maximum rework (ADR-009).

## Validation Status
No firmware dependency. The Qt-free import invariant is enforced by a test in Fáza 1.
Every model/contract change carries its own `HARDWARE_VALIDATION_PENDING` notes;
replace markers with observed results when the robot is available.

`quincy_studio.engine.CONTRACT_VERSION` identifies the Python operation
contract. Studio uses the engine for card creation, drawing recognition and
lesson planning. `synthesize` accepts the selected local speech adapter and
returns `AudioBuffer` for preview or later approval. `recognize_drawing`
returns `Recognition`, including uncertainty and abstention. `plan_lesson`
returns the existing `GeneratedLesson`. `pack` and `unpack` use the existing
`.quincy` format. Call `verify_integrity()` to check file hashes and `projects()`
to read available editable source against the staged files.
Engine verification
