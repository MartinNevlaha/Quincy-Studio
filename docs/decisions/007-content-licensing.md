# ADR-007: Content licensing and distribution policy

**Status:** Historical. See [current notices](../../THIRD_PARTY_NOTICES.md).
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
The repository is licensed Apache-2.0 (`LICENSE`). `README.md:21` states there is no copyright notice on the SD card and none in the included manuals — provenance of the shipped `.ias`/`.snd`/`.pmd` content is unknown, not affirmatively free. The online editor is a third-party service. Generated Slovak audio adds a second licence layer: OmniVoice's **pretrained weights are CC-BY-NC** (code Apache-2.0) per its HF model card, while `rhasspy/piper-voices` is an **MIT** repository (voice dataset licence to be confirmed from its `MODEL_CARD`). CC-BY-NC generated audio has non-commercial constraints that may conflict with distributing a commercial product.

## Decision
Keep all newly written tooling and application code under Apache-2.0. Treat shipped SD-card content strictly as private reference/test fixtures: do not redistribute it verbatim. Slovak content authored by the user/project is user-generated content. For TTS output: use the GPU OmniVoice path for non-commercial/personal use; if commercial distribution is intended, switch generation to a permissively licensed engine (Piper `sk_SK-lili-medium` or an equivalent verified voice) and obtain legal review before release.

## Consequences
**Positive:** clear distribution boundary; avoids inheriting unresolved copyright on original content; engine licences recorded explicitly.
**Negative / trade-offs:** OmniVoice output cannot be assumed commercially usable; a commercial release may require lower-quality Piper voices; translated derivatives need review.

## Alternatives Rejected
- **Ship verbatim copies of the SD content as examples:** unresolved copyright risk despite absence of notices.
- **Assume no notice means public domain:** unsupported inference; explicitly rejected.
- **Assume GPU TTS output is unencumbered:** contradicted by the CC-BY-NC model card; explicitly rejected.

## Validation Status
No firmware dependency. Open items are **legal review** (not hardware validation): determine redistribution rights for derived translations, and confirm whether CC-BY-NC-generated audio is acceptable for the intended distribution model before any public release.
