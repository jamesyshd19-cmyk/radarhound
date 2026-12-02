"""MR context: title/description cleaning (B4).

Review bots append auto-generated blocks (for example release notes) to MR
descriptions between a pair of HTML comments. Strip them before sending
the description to the reviewing model.
"""

from __future__ import annotations

import re

# <!-- This is an auto-generated comment: LABEL --> ... <!-- end of
# auto-generated comment: LABEL -->, for any LABEL.
_BLOCK_RE = re.compile(
    r"<!-- This is an auto-generated comment: (?P<label>[^>]*?) -->"
    r".*?"
    r"<!-- end of auto-generated comment: (?P=label) -->",
    re.DOTALL,
)


def clean_description(text) -> str:
    """Remove auto-generated comment blocks, keep surrounding text."""
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    return _BLOCK_RE.sub("", text)


__all__ = [
    "clean_description",
]
