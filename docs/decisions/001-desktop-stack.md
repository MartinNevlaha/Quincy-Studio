# ADR-001: Desktop stack — Python + PySide6 Qt Widgets

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
Quincy Studio SK must run offline on Windows and Linux, reuse the existing standalone Python scripts (`coordcalc.py`, `decodepy.py`, `decodesnd.py`, `createTestPMD.py`), drive numpy-based geometry, and write SD-card content. There is no build system or package manifest today. A third-party web editor exists at `quincy.uniko.hu`, proving image-to-arm-angle editing in-browser, but browser sandboxes make reliable SD-card write/backup and native audio recording fragile. Offline TTS/STT libraries are predominantly Python-first.

## Decision
Build the application in Python 3.11+ with PySide6 (Qt Widgets) for the GUI, and package with PyInstaller (or `python-briefcase` if cross-platform signing proves necessary). Keep the implementation language uniform across format tooling, editor UI, and audio pipeline.

## Consequences
**Positive:** direct reuse of existing Python/numpy code; one language for tooling and app; Qt `QGraphicsScene` serves both editor and simulator; straightforward offline packaging for Win/Linux; rich native file-dialog/audio support.
**Negative / trade-offs:** PySide6 wheels are large (~100 MB+); LGPL/commercial license obligations must be respected; Widgets vs QML must be chosen (Widgets selected: closer to existing procedural code).

## Alternatives Rejected
- **Tauri (Rust + web UI):** small binary, but formats/IK must be reimplemented or a Python sidecar shipped — two runtimes and duplicated logic.
- **Electron:** easiest port from the web editor, but bundling plus a Python sidecar makes the heaviest, most duplicated package.
- **Web/PWA extension of quincy.uniko.hu:** proven editor, but unreliable SD write/backup and offline recording; retain as reference/spec only, not product.

## Validation Status
No firmware dependency. Packaging must be smoke-tested on both Windows and Linux before release; offline Slovak TTS/STT voice/model availability is a software-level check, not firmware validation.
