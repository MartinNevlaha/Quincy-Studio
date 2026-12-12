# ADR-003: Localization = one complete SD content image per language

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
The repo contains five complete language copies of the shipped SD card (`original_sd_chinese`, `english`, `french`, `hungarian`, `russian`; 510 vs 35 folders respectively). No user-selectable language setting or content-switching file exists. A diff of `original_sd_english/squirre/01.ias:23-30` against the French copy shows quiz answer keys change with language (`[C:s]`/`[C:q]` become `[C:"]`/`[C:c]`, with different `.pmd` targets), so audio alone is insufficient for localization. A verified local GPU TTS path now exists (ADR-004: OmniVoice with Slovak support) which makes generating a full SK voice set realistic offline — but it does **not** change how the firmware consumes content.

## Decision
Produce one complete, self-contained SD content image per language. A Slovak image regenerates the full content set — `.ias` scripts, `.snd` voice files, and any `.pmd` whose quiz answers change, using the ADR-004 offline TTS pipeline with human listening review. SK/EN "modes" are separate images/card sets, not a runtime toggle.

## Consequences
**Positive:** matches the only observed localization mechanism; no firmware feature required; each image can be validated independently and rolled back by swapping cards; local GPU TTS makes voice regeneration practical.
**Negative / trade-offs:** content duplication across languages; keeping translated sets in sync is manual work; users must swap SD content to change language; generated audio inherits TTS engine licence limits (ADR-007).

## Alternatives Rejected
- **Single-SD runtime language toggle:** no evidence of firmware support; likely requires firmware changes.
- **Audio-only `.snd` replacement:** fails because `.ias` quiz mappings are language-dependent (evidence above).
- **Cloud translation/TTS in the packaging step:** violates the offline constraint.

## Validation Status
`HARDWARE_VALIDATION_PENDING`: (1) confirm the firmware accepts a newly generated language content set as an ordinary card set; (2) confirm `Version.txt` handling for custom content (`test_sd_files/version.english.txt:2` says the program checks content version); (3) test whether `C:` quiz payloads accept Slovak diacritics — all observed arguments are single ASCII characters, so romanized answers may be the only SD-only option.
