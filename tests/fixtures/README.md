# Synthetic test fixtures

Every file in this directory is **synthetic**, generated for the test suite.
None of it was copied from, or derived byte-for-byte from, the shipped
`original_sd_*` reference trees; those trees stay reference-only and are never
redistributed as product assets.

- `mini.ias` — ASCII program with one `P:` line and one `C:` quiz line
  (branches `a/b/c/e`), using invented paths under `/mini/`.
- `mini.pmd` — little-endian magic `0x01`, one segment, two points with
  plausible motor angles (left ≈ 50°, right ≈ 120°). 25 bytes total.
- `mini.snd` — 160 samples (320 bytes) of headerless signed 16-bit LE mono
  PCM at 16 kHz: a quiet synthetic 440 Hz tone, not recorded speech.

These fixtures exercise parsing/serialization only; they are not valid
robot content and must not be written to an SD card.
