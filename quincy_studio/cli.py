"""Argparse entry point for the offline, safety-first SD workflow.

Usage: ``python3 -m quincy_studio.cli <subcommand> ...``. All writes are
dry-run by default; no network or optional ML/GUI dependency is imported.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from quincy_formats import (
    QuincyError,
    backup_sd_image,
    build_manifest,
    diff_sd_images,
    manifest_digest,
    restore_sd_image,
    validate_sd_image,
    write_content_set,
    write_manifest,
)
from quincy_studio.packaging import build_complete_sd_image

DIFF_LABELS = {"added": "Pridané", "removed": "Odstránené", "modified": "Zmenené"}


def _print_issues(issues) -> None:
    for issue in issues:
        print(f"  [{issue.severity}] {issue.code} {issue.path}: {issue.message}")


def _cmd_validate(args: argparse.Namespace) -> int:
    report = validate_sd_image(Path(args.root))
    errors = sum(issue.severity == "error" for issue in report.issues)
    warnings = sum(issue.severity == "warning" for issue in report.issues)
    state = "OK" if report.ok else "CHYBA"
    print(f"Overenie: {state} (Chyby: {errors}, Upozornenia: {warnings})")
    _print_issues(report.issues)
    return 0 if report.ok else 1


def _cmd_manifest(args: argparse.Namespace) -> int:
    root = Path(args.root)
    manifest = build_manifest(root)
    out = Path(args.out) if args.out else root / "manifest.json"
    write_manifest(manifest, out)
    print(f"Manifest zapísaný: {out} ({len(manifest.entries)} súborov)")
    print(f"Otlač manifestu (SHA-256): {manifest_digest(manifest)}")
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    report = backup_sd_image(Path(args.root), Path(args.dest), overwrite=args.overwrite)
    print(f"Záloha vytvorená: {report.backup_path} ({len(report.copied)} súborov)")
    _print_issues(report.issues)
    return 0 if report.manifest_ok else 1


def _cmd_restore(args: argparse.Namespace) -> int:
    report = restore_sd_image(Path(args.backup), Path(args.dest), overwrite=args.overwrite)
    print(f"Obnovenie dokončené: {args.dest} ({len(report.copied)} súborov)")
    _print_issues(report.issues)
    return 0 if report.manifest_ok else 1


def _cmd_build(args: argparse.Namespace) -> int:
    dry_run = not args.apply
    report = build_complete_sd_image(
        Path(args.content_set),
        Path(args.base_card),
        Path(args.dest),
        dry_run=dry_run,
        backup_path=Path(args.backup) if args.backup else None,
    )
    if dry_run:
        print(
            f"Suchý beh kompletného obrazu: {len(report.copied)} súborov by sa zapísalo, "
            f"{len(report.skipped)} bez zmeny"
        )
    else:
        state = "OK" if report.manifest_ok else "CHYBA"
        print(
            f"Kompletný obraz zapísaný: {len(report.copied)} súborov, "
            f"overenie manifestu: {state}"
        )
    _print_issues(report.issues)
    return 0 if report.manifest_ok else 1


def _cmd_diff(args: argparse.Namespace) -> int:
    entries = diff_sd_images(Path(args.a), Path(args.b))
    counts = Counter(entry.kind for entry in entries)
    print(f"Rozdiel: {len(entries)} položiek")
    for kind, label in DIFF_LABELS.items():
        print(f"  {label}: {counts[kind]}")
    for entry in entries:
        print(f"  [{DIFF_LABELS[entry.kind]}] {entry.path}: {entry.detail}")
    return 0


def _cmd_quincy_source(args: argparse.Namespace) -> int:
    from zipfile import BadZipFile

    from quincy_studio.packaging.quincy_pkg import PackageIntegrityError, unpack

    try:
        source = unpack(args.archive).editable_source()
    except (PackageIntegrityError, BadZipFile) as exc:
        print(f"Chyba: {exc}", file=sys.stderr)
        return 1
    if source is None:
        print("Balík neobsahuje editovateľné projekty.", file=sys.stderr)
        return 1
    if args.output is None:
        sys.stdout.write(source.decode("utf-8"))
    else:
        with args.output.open("xb") as stream:
            stream.write(source)
    return 0


def _cmd_write(args: argparse.Namespace) -> int:
    dry_run = not args.apply
    report = write_content_set(
        Path(args.content_set),
        Path(args.dest),
        dry_run=dry_run,
        backup_path=Path(args.backup) if args.backup else None,
    )
    if dry_run:
        print(
            f"Skúšobný zápis: {len(report.copied)} súborov by sa zapísalo, "
            f"{len(report.skipped)} bez zmeny"
        )
    else:
        state = "OK" if report.manifest_ok else "CHYBA"
        print(f"Zápis dokončený: {len(report.copied)} súborov, overenie manifestu: {state}")
    _print_issues(report.issues)
    return 0 if report.manifest_ok else 1


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser; each subcommand stores its handler."""
    parser = argparse.ArgumentParser(
        prog="quincy_studio.cli",
        description="Quincy Studio SK — bezpečná práca s SD kartou (offline)",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="overiť obsah SD karty")
    validate.add_argument("root", help="koreňový adresár SD karty")
    validate.set_defaults(handler=_cmd_validate)

    manifest = commands.add_parser("manifest", help="vytvoriť SHA-256 manifest")
    manifest.add_argument("root", help="koreňový adresár SD karty")
    manifest.add_argument("--out", help="cesta výstupného JSON (predvolene <root>/manifest.json)")
    manifest.set_defaults(handler=_cmd_manifest)

    backup = commands.add_parser("backup", help="zálohovať SD kartu")
    backup.add_argument("root", help="koreňový adresár SD karty")
    backup.add_argument("--dest", required=True, help="adresár zálohy")
    backup.add_argument("--overwrite", action="store_true", help="prepísať existujúcu zálohu")
    backup.set_defaults(handler=_cmd_backup)

    restore = commands.add_parser("restore", help="obnoviť SD kartu zo zálohy")
    restore.add_argument("backup", help="adresár zálohy s manifestom")
    restore.add_argument("--dest", required=True, help="cieľový koreň SD karty")
    restore.add_argument("--overwrite", action="store_true", help="prepísať existujúce súbory")
    restore.set_defaults(handler=_cmd_restore)

    diff = commands.add_parser("diff", help="porovnať dva obrazy SD karty")
    diff.add_argument("a", help="prvý koreň SD karty")
    diff.add_argument("b", help="druhý koreň SD karty")
    diff.set_defaults(handler=_cmd_diff)

    write = commands.add_parser("write", help="skúšobný zápis alebo zápis obsahu na kartu")
    write.add_argument("content_set", help="adresár pripraveného obsahu s manifestom")
    write.add_argument("--dest", required=True, help="cieľový koreň SD karty")
    write.add_argument("--backup", help="adresár overenej zálohy (vyžadovaný pre --apply)")
    mode = write.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="len zobraziť zmeny (predvolené)")
    mode.add_argument("--apply", action="store_true", help="reálne zapísať po overení zálohy")
    write.set_defaults(handler=_cmd_write)

    build = commands.add_parser(
        "build", help="postaviť kompletný samostatný obraz z obsahu + základovej karty"
    )
    build.add_argument("content_set", help="adresár pripraveného obsahu s manifestom")
    build.add_argument("--base-card", required=True, dest="base_card",
                       help="koreň pôvodnej karty so súborom Effects/ (firmvérová infraštruktúra)")
    build.add_argument("--dest", required=True, help="cieľový koreň SD karty")
    build.add_argument("--backup", help="adresár overenej zálohy (vyžadovaný pre --apply)")
    bmode = build.add_mutually_exclusive_group()
    bmode.add_argument("--dry-run", action="store_true", help="len zobraziť zmeny (predvolené)")
    bmode.add_argument("--apply", action="store_true", help="reálne zapísať po overení zálohy")
    build.set_defaults(handler=_cmd_build)

    quincy_source = commands.add_parser("quincy-source", help="vyčítať overené editovateľné projekty z balíka .quincy")
    quincy_source.add_argument("archive", type=Path, help="balík .quincy")
    quincy_source.add_argument("--output", type=Path, help="nový súbor JSON (predvolene štandardný výstup)")
    quincy_source.set_defaults(handler=_cmd_quincy_source)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI; map specific errors to Slovak, contextual stderr messages."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (QuincyError, OSError) as exc:
        print(f"Chyba: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
