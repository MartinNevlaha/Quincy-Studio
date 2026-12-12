# ADR-005: Drawing import — SVG-primary with optimized IK

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
`.pmd` stores float32 left/right motor angle pairs (`README.md:47-58`). `coordcalc.coord_to_angles` brute-forces ~500x500 = 250,000 IK evaluations per point (`coordcalc.py:88-92`) over angle windows L 10-110 degrees, R 70-170 degrees with 0.2-degree steps and 0.1 cm rounding — far too slow for importing a drawing with thousands of points. The online editor (`quincy.uniko.hu`) proves image-to-arm-angle editing, and a source SVG ships inside the SD content (`original_sd_chinese/1bamboo/1zhuzi.svg`).

## Decision
Make SVG the primary import format; support PNG/JPEG via vector tracing. Convert paths to point sequences, then to motor angles through an optimized lookup table or analytic inverse kinematics with vectorized numpy — deterministic output, no reliance on a runtime web service. Keep `angles_to_coord` as the reference renderer for verification.

## Consequences
**Positive:** usable import performance; one deterministic geometry path for editor, simulator, and card generation; native SVG preserves stroke structure better than raster sampling.
**Negative / trade-offs:** LUT/analytic IK must be validated against the reference brute-force function; reachable workspace is bounded by the observed angle windows; complex raster tracing may still need simplification.

## Alternatives Rejected
- **Brute-force IK per point (status quo):** ~250k evaluations per point is unusable at production scale.
- **Pure pixel-to-angle raster mapping:** loses stroke semantics and produces noisy, oversampled motor commands.
- **Delegating conversion to the online editor at runtime:** requires a browser/network and cannot be bundled offline.

## Validation Status
Geometry correctness is verifiable offline against `angles_to_coord`. `HARDWARE_VALIDATION_PENDING`: verify generated `.pmd` files draw correctly on the real robot, including pen-lift behavior, reachable bounds, and segment/point-count limits.
