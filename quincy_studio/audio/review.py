"""Human listening-approval state machine for generated voice clips.

A generated clip is never shippable until a human has listened to it and
approved it. Regenerating a clip always invalidates a previous approval.
State names mirror the Slovak UI (``docs/plans/quincy-studio-sk-ux.md §5A.2``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class ClipState(str, Enum):
    NEVYGENEROVANE = "NEVYGENEROVANÉ"
    SYNTETIZUJE = "SYNTETIZUJE"
    NESCHVALENE = "NESCHVÁLENÉ"
    POCUVANE = "POČÚVANÉ"
    SCHVALENE = "SCHVÁLENÉ"
    V_SADE = "v sade"


class ReviewError(Exception):
    """Base class for approval-gate failures."""


class InvalidTransitionError(ReviewError):
    """An action was attempted from a state that does not allow it."""

    def __init__(
        self, clip_id: str, current: ClipState, action: str, allowed: tuple[ClipState, ...]
    ) -> None:
        self.clip_id = clip_id
        self.current = current
        self.action = action
        expected = ", ".join(state.value for state in allowed)
        super().__init__(
            f"clip {clip_id!r}: {action!r} not allowed from {current.value!r} "
            f"(expected: {expected})"
        )


class UnapprovedClipError(ReviewError):
    """A clip that has not passed human review was added to a content set."""

    def __init__(self, clip_id: str, state: ClipState) -> None:
        self.clip_id = clip_id
        self.state = state
        super().__init__(
            f"clip {clip_id!r} is {state.value!r}; only {ClipState.SCHVALENE.value!r} "
            "clips may be added to a content set (listen and approve first)"
        )


@dataclass(slots=True)
class ClipReview:
    """Mutable review record for one synthesized ``.snd`` clip."""

    clip_id: str
    state: ClipState = ClipState.NEVYGENEROVANE
    engine: str | None = None
    model: str | None = None
    approved_at: str | None = None

    def _require(self, action: str, allowed: tuple[ClipState, ...]) -> None:
        if self.state not in allowed:
            raise InvalidTransitionError(self.clip_id, self.state, action, allowed)

    def start_synthesis(self) -> None:
        """Begin synthesis from the initial state."""
        self._require("start_synthesis", (ClipState.NEVYGENEROVANE,))
        self.state = ClipState.SYNTETIZUJE

    def mark_generated(self, *, engine: str, model: str) -> None:
        """Record the engine/model that produced the audio; await listening."""
        self._require("mark_generated", (ClipState.SYNTETIZUJE,))
        self.engine = engine
        self.model = model
        self.approved_at = None
        self.state = ClipState.NESCHVALENE

    def mark_listened(self) -> None:
        """Record that a human played the clip."""
        self._require("mark_listened", (ClipState.NESCHVALENE,))
        self.state = ClipState.POCUVANE

    def approve(self, *, timestamp: str | None = None) -> None:
        """Approve a listened clip, stamping engine/model/time for audit."""
        self._require("approve", (ClipState.POCUVANE,))
        if timestamp is None:
            timestamp = datetime.now(timezone.utc).isoformat()
        if not self.engine or not self.model:
            raise ReviewError(
                f"clip {self.clip_id!r} cannot be approved without engine/model metadata"
            )
        self.approved_at = timestamp
        self.state = ClipState.SCHVALENE

    def regenerate(self) -> None:
        """Invalidate any approval: new audio must be listened to again."""
        self.state = ClipState.NESCHVALENE
        self.engine = None
        self.model = None
        self.approved_at = None

    def add_to_set(self) -> None:
        """Move an approved clip into a content set."""
        if self.state is not ClipState.SCHVALENE:
            raise UnapprovedClipError(self.clip_id, self.state)
        self.state = ClipState.V_SADE


def add_to_set(clip: ClipReview) -> None:
    """Gate entry to a content set; only human-approved clips may pass."""
    clip.add_to_set()
