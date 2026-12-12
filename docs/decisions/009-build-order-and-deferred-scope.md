# ADR-009: Build order and deferred scope

**Status:** Proposed
**Date:** 2026-11-27
**Deciders:** Strategic Architect; coordinator approval pending

## Context
The request spans roughly six independent products (format tooling, editor, audio/TTS, content authoring, card/SD packaging, optional AI/greetings/Christmas content). There is no test harness, no hardware in hand, and multiple firmware behaviors are unverified. Attempting all features at once would maximize rework and delay any usable deliverable.

## Decision
Deliver in this order: (1) `quincy_formats` library + validator/backup/diff; (2) IAS/PMD editor + image import; (3) audio pipeline + Slovak TTS (local GPU OmniVoice primary, Piper CPU fallback per ADR-004); (4) content authoring; (5) card generation + SD builder. Defer the optional AI assistant, Christmas pack, and personalized greetings until the core five are working; fold the simulator into phase 2 per ADR-008.

## Consequences
**Positive:** each phase produces standalone value and shrinks risk early; safety tooling precedes any SD write; hardware-dependent assumptions get isolated and can be validated when the robot arrives.
**Negative / trade-offs:** visibly "flashy" features ship last; some architecture must accommodate later additions without rework.

## Alternatives Rejected
- **Big-bang, all features in parallel:** maximum rework risk with unverified firmware and no test suite.
- **Starting with AI/greeting content:** depends on every unverified pipeline and delivers no foundational capability.

## Validation Status
No firmware dependency for the ordering itself. Each phase carries forward its own validation notes; re-open the relevant ADRs when the real robot is available and replace every `HARDWARE_VALIDATION_PENDING` marker with observed results.
