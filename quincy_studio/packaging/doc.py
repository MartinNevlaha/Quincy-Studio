"""Slovak, human-readable rendering of SD validation and backup reports.

Used by both the CLI and the GUI report view. Pure presentation: no filesystem
access, no device writes and no network calls.
"""

from __future__ import annotations

from quincy_formats import ValidationReport, WriteReport


def render_sd_manifest_report(report: WriteReport | ValidationReport) -> str:
    """Render a :class:`WriteReport` or :class:`ValidationReport` in Slovak.

    Issues are listed verbatim (code, path, message) so the operator can see
    exactly which safety gate fired. A constant footer reminds the reader that
    every robot-facing claim is still HARDWARE_VALIDATION_PENDING.
    """
    lines = ["Správa o validácii a zálohe SD karty"]
    if isinstance(report, WriteReport):
        lines.append(f"Manifest: {'OK' if report.manifest_ok else 'CHYBA'}")
        backup = str(report.backup_path) if report.backup_path is not None else "žiadna"
        lines.append(f"Záloha: {backup}")
        lines.append(f"Skopíované súbory: {len(report.copied)}")
        lines.append(f"Preskočené (zhodné) súbory: {len(report.skipped)}")
        issues = report.issues
    elif isinstance(report, ValidationReport):
        lines.append(f"Výsledok validácie: {'OK' if report.ok else 'CHYBA'}")
        issues = report.issues
    else:
        raise TypeError(
            f"render_sd_manifest_report expects a WriteReport or ValidationReport, "
            f"got {type(report).__name__}"
        )

    if issues:
        lines.append("Pripomienky:")
        for issue in issues:
            severity = "CHYBA" if issue.severity == "error" else "VAROVANIE"
            target = f" ({issue.path})" if issue.path else ""
            lines.append(f"  - {severity} {issue.code}{target}: {issue.message}")
    else:
        lines.append("Bez pripomienok.")
    lines.append("Stav hardvéru: HARDWARE_VALIDATION_PENDING")
    return "\n".join(lines)
