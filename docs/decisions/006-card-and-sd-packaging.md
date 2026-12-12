# ADR-006: Card and SD packaging — 7-char IDs, QR payloads, manifest, safe writes

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
QR payloads are `!A<object>`, `!B<letter>000000`, `!B<number>000000` and object names map directly to folder names (`README.md:23-32`). All folder names across all five SD copies are exactly 7 characters (`zebra00`, `squirre`, `a000001`); filenames may be longer, so VFAT long names work but the folder ID is a QR-payload convention. `Version.txt` content version is checked by the firmware (`test_sd_files/version.english.txt:2`). Both `.pmd` and `.PMD` occur, so writes must be case-exact. SD writes can destroy the original content.

## Decision
Use canonical 7-character card IDs, generate `!A`/`!B` QR payloads from them, and build SD images in a staging directory. Every image carries a manifest with SHA-256 checksums. Writing to a physical SD requires an automatic backup of the target and a mandatory dry-run/preview step; no in-place edits.

## Consequences
**Positive:** reproducible, verifiable images; data loss prevented by backup + dry-run; checksums detect corruption and drift; naming matches all observed cards.
**Negative / trade-offs:** extra staging/storage and an extra user step; manifest is not interpreted by the robot (tooling-only); long/diacritic IDs are excluded by convention.

## Alternatives Rejected
- **Direct in-place editing of the SD card:** unacceptable risk to irreplaceable original content.
- **No manifest or checksums:** no way to detect corruption or prove a backup matches the source.
- **Arbitrary-length folder names:** inconsistent with every observed QR payload and likely rejected or unrecognizable.

## Validation Status
`HARDWARE_VALIDATION_PENDING`: (1) that generated QR codes are recognized by the robot's camera at printed size/contrast; (2) that new 7-character folder IDs are accepted as valid cards; (3) exact `Version.txt` requirements for custom content; (4) whether `!B` letter/number payloads accept extended symbols beyond the observed ASCII set.
