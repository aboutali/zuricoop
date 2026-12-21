from __future__ import annotations

from dataclasses import dataclass, field

from ..extract import Extraction


@dataclass
class SourceText:
    """What an adapter returns: text for hashing and extraction, or a ready extraction."""

    url: str
    text: str = ""
    not_modified: bool = False
    # Adapters with exact selectors skip the LLM and return listings directly.
    extraction: Extraction | None = None
    warnings: list[str] = field(default_factory=list)
