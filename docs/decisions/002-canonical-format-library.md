# ADR-002: Canonical `quincy_formats` library

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
Format knowledge is currently duplicated across standalone scripts. Both `createTestPMD.py:9-20` and `decodepy.py:17-28` define `writeFloat` twice, the second definition packing `'i'` instead of `'f'`; `struct` uses native byte order in all scripts (little-endian only by host accident). `README.md:33-58` is the authoritative spec and must win over script behavior. Two file extensions (`.pmd`, `.PMD`) coexist (`AGENTS.md`). A GUI plus CLI validators plus backup tooling all need the same parse/emit logic.

## Decision
Extract one importable `quincy_formats` package: `.ias` parser/emitter, `.pmd` reader/writer, `.snd` codec helpers, and a structural validator. All byte order explicit as `<` (little-endian) regardless of host. Root scripts become thin clients or are retired; the package is the single source of truth and the first component to receive a real test suite.

## Consequences
**Positive:** no duplicated struct logic; the known `writeFloat` bug is fixed once; cross-platform correctness; testable offline against all five SD copies; validator and GUI share one implementation.
**Negative / trade-offs:** migration of existing scripts; strict little-endian may change output on any future big-endian host; preserving the `0x01` magic and exact segment structure is mandatory for compatibility.

## Alternatives Rejected
- **Per-tool duplicated struct code (status quo):** caused the duplicated definition bug and native-endian ambiguity.
- **Compiled C/Rust extension for parsing:** unnecessary complexity for kilobyte-scale files and no performance need.

## Validation Status
Library correctness is fully verifiable offline. `HARDWARE_VALIDATION_PENDING`: files emitted by the writer must be accepted by the real robot once available — verify `.ias` grammar, `.pmd` segment/point counts and float pairs, and `.snd` playback.
