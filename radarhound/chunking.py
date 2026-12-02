"""Chunking: group changed files into review chunks (B1a).

Files are ordered by directory; a file and its test stay together (the
test's file name is ``<Name>Test.<ext>`` or ``test_<name>.<ext>`` where
``<Name>`` is a changed non-test file). Chunks are filled up to
``chunk_diff_lines`` diff lines; a single file larger than the limit gets
its own chunk. Docs files are left out unless the router counted them as
code (``review_agent_docs``).
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field


@dataclass
class Chunk:
    files: list = field(default_factory=list)
    diff_lines: int = 0
    related: dict = field(default_factory=dict)
    hunt: dict = field(default_factory=dict)


def _stem(path):
    base = posixpath.basename(str(path).replace("\\", "/"))
    if "." in base:
        return base.rsplit(".", 1)[0]
    return base


def _test_base(stem):
    """Return the <Name> a test file belongs to, or None."""
    if stem.startswith("test_") and len(stem) > 5:
        return stem[5:]
    if stem.endswith("Test") and len(stem) > 4:
        return stem[:-4]
    return None


def make_chunks(scope, diff_text_by_file, cfg, doc_verdicts=None):
    """Group ``scope.files`` into chunks. Returns ``list[Chunk]``.

    ``doc_verdicts`` maps a docs path to its doctype verdict; only
    entries with kind "decision" are included as document chunks.
    When omitted, every docs file is excluded (B1a behaviour).
    """
    from .router import is_docs_file, is_reviewed_doc, is_test_file

    texts = {}
    for key, value in (diff_text_by_file or {}).items():
        texts[str(key).replace("\\", "/")] = value or ""

    def lines_of(path):
        text = texts.get(str(path).replace("\\", "/"), "")
        if not text:
            return 0
        return len(text.splitlines())

    code_included = []
    doc_included = []
    for scope_item in scope.files:
        if is_reviewed_doc(scope_item.path, cfg, doc_verdicts):
            doc_included.append(scope_item)
        elif is_docs_file(scope_item.path, cfg):
            continue
        else:
            code_included.append(scope_item)

    def sort_key(item):
        directory = posixpath.dirname(item.path.replace("\\", "/"))
        return (directory, item.path)

    code_included.sort(key=sort_key)
    doc_included.sort(key=sort_key)

    mains_by_stem = {}
    for item in code_included:
        if not is_test_file(item.path, cfg):
            mains_by_stem.setdefault(_stem(item.path).lower(), []).append(item.path)

    paired = {}  # test path -> main path
    tests_of_main = {}
    for item in code_included:
        if is_test_file(item.path, cfg):
            base = _test_base(_stem(item.path))
            if base is not None and base.lower() in mains_by_stem:
                main = sorted(mains_by_stem[base.lower()])[0]
                paired[item.path] = main
                tests_of_main.setdefault(main, []).append(item.path)

    code_units = []
    used = set()
    for item in code_included:
        if item.path in used:
            continue
        if item.path in tests_of_main:
            group = [item.path] + sorted(tests_of_main[item.path])
            used.update(group)
            code_units.append(group)
        elif item.path in paired:
            # Its main comes later in directory order; the main emits the
            # group. If the main was already emitted, this is used already.
            continue
        else:
            used.add(item.path)
            code_units.append([item.path])

    doc_units = [[item.path] for item in doc_included]

    try:
        limit = int(cfg.chunk_diff_lines)
    except (TypeError, ValueError):
        limit = 1200
    if limit <= 0:
        limit = 1200

    chunks = []
    current = []
    current_lines = 0

    def flush():
        nonlocal current, current_lines
        if current:
            chunks.append(Chunk(files=list(current), diff_lines=current_lines))
            current = []
            current_lines = 0

    for group in code_units:
        group_lines = sum(lines_of(path) for path in group)
        if group_lines > limit:
            flush()
            chunks.append(Chunk(files=list(group), diff_lines=group_lines))
        elif current and current_lines + group_lines > limit:
            flush()
            current = list(group)
            current_lines = group_lines
        else:
            current.extend(group)
            current_lines += group_lines
    flush()

    doc_current = []
    doc_current_lines = 0

    def flush_docs():
        nonlocal doc_current, doc_current_lines
        if doc_current:
            chunks.append(
                Chunk(files=list(doc_current), diff_lines=doc_current_lines))
            doc_current = []
            doc_current_lines = 0

    for group in doc_units:
        group_lines = sum(lines_of(path) for path in group)
        if group_lines > limit:
            flush_docs()
            chunks.append(Chunk(files=list(group), diff_lines=group_lines))
        elif doc_current and doc_current_lines + group_lines > limit:
            flush_docs()
            doc_current = list(group)
            doc_current_lines = group_lines
        else:
            doc_current.extend(group)
            doc_current_lines += group_lines
    flush_docs()
    return chunks
