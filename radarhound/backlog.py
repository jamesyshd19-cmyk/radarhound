"""Backlog matching: mark findings already tracked in backlog files (B31).

A markdown backlog file holds rows like ``| X50 | <item> | <why> |``.
``load_rows`` reads those rows; ``identifiers`` extracts the code-like
tokens of a text; ``match`` returns the first row sharing enough
identifiers with a finding.
"""

from __future__ import annotations

import re
from pathlib import Path

_ID_RE = re.compile(r"^[A-Z]{0,3}\d+$")
_BACKTICK_RE = re.compile(r"`([^`]*)`")
_DOTTED_RE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
_WORD_RE = re.compile(r"\w+")
_CAMEL_RE = re.compile(r"[a-z]+[A-Z]\w*")
_PASCAL_RE = re.compile(r"[A-Z][a-z0-9]+[A-Z]\w*")
_SNAKE_RE = re.compile(r"\w+_\w+")
_FILE_RE = re.compile(r"\w+\.(?:kt|kts|py|php|ts|js|java|xml|sql)")

_EXTS = ("kt", "kts", "py", "php", "ts", "js", "java", "xml", "sql")


def load_rows(root, files):
    """Read backlog rows from ``files`` under ``root``.

    Every markdown table line ``| <id> | <rest> |`` whose first cell
    (stripped, ``**`` removed) matches ``^[A-Z]{0,3}\\d+$`` becomes
    ``{"id": id, "file": rel, "text": rest}``. Missing or unreadable
    files are skipped silently; header (``| # | ...``) and separator
    (``|---|``) rows never match.
    """
    rows = []
    base = Path(root)
    for name in files or []:
        try:
            text = (base / str(name)).read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|") or not stripped.endswith("|"):
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if len(cells) < 2:
                continue
            first = cells[0].replace("**", "").strip()
            if not _ID_RE.match(first):
                continue
            rest = " | ".join(cells[1:]).strip()
            rows.append({"id": first, "file": str(name), "text": rest})
    return rows


def identifiers(text):
    """Return the lowercased code-like identifier tokens of ``text``.

    Tokens come from backticked spans (split on non-word characters,
    keeping dotted pairs whole, e.g. ``existingline.quantity``) plus
    code-looking words anywhere: dotted ``a.b``, camelCase
    (``[a-z]+[A-Z]\\w*``), PascalCase with an inner capital
    (``[A-Z][a-z0-9]+[A-Z]\\w*``), snake_case (``\\w+_\\w+``), file
    names (``\\w+\\.(kt|kts|py|php|ts|js|java|xml|sql)``) and their
    stems. Tokens shorter than 4 chars are dropped.
    """
    out = set()
    text = str(text or "")

    def _add(token):
        lowered = str(token or "").lower()
        if len(lowered) >= 4:
            out.add(lowered)

    for span in _BACKTICK_RE.findall(text):
        for token in _DOTTED_RE.findall(span):
            _add(token)
        for token in _WORD_RE.findall(span):
            _add(token)
    for token in _DOTTED_RE.findall(text):
        _add(token)
    for pattern in (_CAMEL_RE, _PASCAL_RE, _SNAKE_RE):
        for token in pattern.findall(text):
            _add(token)
    for token in _FILE_RE.findall(text):
        _add(token)
        _add(token.rsplit(".", 1)[0])
    return out


def match(finding, rows, min_shared):
    """Return the first backlog row id matching ``finding``, or None.

    The finding ids are ``identifiers(title + body + trigger)`` plus
    the stem of ``finding["file"]``. The first row whose identifiers
    share at least ``min_shared`` tokens with the finding, at least
    one of them not the file stem, gives its id. None when ``rows``
    is empty.
    """
    rows = list(rows or [])
    if not rows:
        return None
    try:
        want = int(min_shared)
    except (TypeError, ValueError):
        return None
    finding = finding or {}
    try:
        text = " ".join(
            str(finding.get(key) or "") for key in ("title", "body", "trigger"))
    except Exception:
        text = ""
    found = set(identifiers(text))
    stem = ""
    try:
        stem = Path(str(finding.get("file") or "")).stem.lower()
    except Exception:
        stem = ""
    if stem:
        found.add(stem)
    for row in rows:
        if not isinstance(row, dict):
            continue
        shared = found & identifiers(row.get("text") or "")
        if len(shared) >= want and (shared - {stem} if stem else shared):
            return row.get("id")
    return None
