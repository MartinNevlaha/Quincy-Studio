# ADR-008: Simulator as an editor viewport (phase 1)

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
`decodepy.py` renders `.pmd` through a pygame window using a hardcoded nonexistent path (`sd//testbur//S02.pmd`), calls `sys.exit()` without importing `sys`, and requires pygame (not installed per `AGENTS.md`). The online editor already displays editable geometry with X/Y and L/R angle readouts. `PySide6` (ADR-001) provides `QGraphicsScene`, and `quincy_formats` (ADR-002) plus `angles_to_coord` can render arm geometry without a second GUI framework.

## Decision
Implement the drawing/arm-movement simulator as a viewport inside the Qt editor in phase 1, not as a standalone pygame application. Reuse the canonical geometry functions so the preview and exported `.pmd` share one code path.

## Consequences
**Positive:** no second GUI dependency; editing and preview stay in sync; smaller install and simpler packaging; faster delivery.
**Negative / trade-offs:** lower physical fidelity (no real motor dynamics, speed, or pen-lift simulation in phase 1); users wanting a standalone simulator must wait for a later phase.

## Alternatives Rejected
- **Standalone pygame app (extend `decodepy.py`):** second dependency, brittle hardcoded paths, and a disconnected preview/export pipeline.
- **External 3D simulator:** high effort, offline packaging complexity, no evidence it improves card compatibility.

## Validation Status
Offline correctness is checkable by comparing rendered points against `angles_to_coord`. `HARDWARE_VALIDATION_PENDING`: confirm the viewport's reachable workspace and stroke order correspond to real robot behavior before presenting it as an accurate simulation.
