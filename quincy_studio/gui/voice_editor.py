"""Slovak voice editor: synthesize → listen → approve → add to set.

The widget drives a :class:`ClipReview` gate: a clip may enter a content set
only after a human listened to it and approved it. PySide6 is imported lazily.

HARDWARE_VALIDATION_PENDING: SK pronunciation through the device speaker must
be checked on the physical robot after approval.
"""

from __future__ import annotations

from collections.abc import Callable

from quincy_studio.audio.review import ClipReview, ClipState


def build_voice_editor(*, clip_id: str = "L01.snd", on_synthesize: Callable[[str], None] | None = None):
    """Build a voice-review panel whose add button is approval-gated.

    ``on_synthesize`` is an optional hook for the real TTS adapter; the panel
    itself only advances the review state machine (never synthesizes audio).
    """
    from PySide6.QtWidgets import (
        QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
    )

    editor = QGroupBox("Editor hlasu")
    layout = QVBoxLayout(editor)
    text = QLineEdit()
    text.setPlaceholderText("Slovenský text, napr. „Toto je jahoda.“")
    text.setAccessibleName("Text hlasu")
    layout.addWidget(text)
    status = QLabel()
    status.setObjectName("voiceStatus")
    status.setAccessibleName("Stav schválenia klipu")
    layout.addWidget(status)
    note = QLabel(
        "Cieľový formát: 16 kHz / mono / 16-bit PCM · LEN OFFLINE · "
        "HARDWARE_VALIDATION_PENDING: výslovnosť overte na robote."
    )
    note.setWordWrap(True)
    layout.addWidget(note)

    row = QHBoxLayout()
    buttons = {}
    for key, caption in (
        ("synthesize", "Syntetizovať"), ("listen", "▶ Vypočuť"),
        ("approve", "✓ Schváliť"), ("add", "Pridať do sady"),
    ):
        button = QPushButton(caption)
        button.setObjectName(f"voice_{key}")
        buttons[key] = button
        row.addWidget(button)
    layout.addLayout(row)

    clip = ClipReview(clip_id)

    def refresh() -> None:
        status.setText(f"Stav: {clip.state.value}")
        buttons["listen"].setEnabled(clip.state is ClipState.NESCHVALENE)
        buttons["approve"].setEnabled(clip.state is ClipState.POCUVANE)
        buttons["add"].setEnabled(clip.state is ClipState.SCHVALENE)

    def synthesize() -> None:
        if clip.state is ClipState.NEVYGENEROVANE:
            clip.start_synthesis()
            clip.mark_generated(engine="offline", model="local-preview")
        else:
            clip.regenerate()  # any new audio invalidates a previous approval
        if on_synthesize is not None:
            on_synthesize(text.text())
        refresh()

    def listen() -> None:
        clip.mark_listened()
        refresh()

    def approve() -> None:
        clip.approve()
        refresh()

    def add() -> None:
        clip.add_to_set()  # raises UnapprovedClipError for an unapproved clip
        refresh()

    buttons["synthesize"].clicked.connect(synthesize)
    buttons["listen"].clicked.connect(listen)
    buttons["approve"].clicked.connect(approve)
    buttons["add"].clicked.connect(add)
    editor.clip_review = clip
    refresh()
    return editor
