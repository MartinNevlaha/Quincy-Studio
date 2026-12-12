"""Experimental, opt-in AI assistant adapters (off by default).

The default assistant uses deterministic local templates only: no network,
no quality guarantee, human review required. HARDWARE_VALIDATION_PENDING
applies to every generated robot-facing asset.
"""

from .assistant import (
    AIAssistant,
    LocalTemplateAssistant,
    NetworkAssistant,
    default_assistant,
)

__all__ = [
    "AIAssistant",
    "LocalTemplateAssistant",
    "NetworkAssistant",
    "default_assistant",
]
