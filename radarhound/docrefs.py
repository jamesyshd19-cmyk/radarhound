"""Paths cited in changed docs that do not exist at head (#148).

Model-free: every changed document, prose or decision, is read for
repository paths on the lines this change adds, and each path is looked up
in the head commit's tree. A path that is not there is listed in the
report, so a doc that names hundreds of files is not passed over silently.
"""

from __future__ import annotations

import re

# A path with at least one "/" and a file extension, optionally with
# ":line" or ":start-end". Not preceded by a word character, "/" or "." so
# URLs ("https://host/a.py") and absolute paths ("/usr/x.py") are skipped.
_PATH_RE = re.compile(
    r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]*\.[A-Za-z0-9]{1,8})"
    r"(?::\d+(?:-\d+)?)?(?![\w/])")
_GLOB_CHARS = set("*?[]{}<>$")
MAX_PER_REVIEW = 50


def head_tree(root, head_sha):
    """Every file path at ``head_sha`` and every folder above one."""
    from . import gitutil as gitutil_mod

    out = gitutil_mod.run(
        ["ls-tree", "-r", "--name-only", head_sha], cwd=str(root))
    files = set()
    folders = set()
    for raw in out.splitlines():
        path = raw.strip()
        if not path:
            continue
        files.add(path)
        parts = path.split("/")
        for end in range(1, len(parts)):
            folders.add("/".join(parts[:end]))
    return files, folders


def cited_paths(text):
    """``[path, ...]`` cited in ``text``, in order, each once."""
    seen = []
    for match in _PATH_RE.finditer(str(text or "")):
        path = match.group(1).rstrip(".")
        if path.startswith("./"):
            path = path[2:]
        if not path or set(path) & _GLOB_CHARS or path in seen:
            continue
        if path.startswith(("http", "www.")):
            continue
        seen.append(path)
    return seen


def missing_refs(added_by_doc, files, folders, limit=MAX_PER_REVIEW):
    """``[{"doc", "line", "ref"}]`` for cited paths not in the head tree.

    ``added_by_doc`` maps a doc path to ``{line number: added text}``. A
    path is resolved from the repository root and from the doc's own
    folder; it exists when either names a file or a folder at head.
    """
    out = []
    for doc in sorted(added_by_doc):
        doc_dir = doc.rsplit("/", 1)[0] if "/" in doc else ""
        for line_no in sorted(added_by_doc[doc]):
            for ref in cited_paths(added_by_doc[doc][line_no]):
                candidates = [ref]
                if doc_dir:
                    candidates.append(_join(doc_dir, ref))
                if any(c in files or c in folders for c in candidates):
                    continue
                out.append({"doc": doc, "line": line_no, "ref": ref})
                if len(out) >= limit:
                    return out
    return out


def _join(folder, ref):
    parts = folder.split("/")
    for piece in ref.split("/"):
        if piece == "..":
            if parts:
                parts.pop()
        elif piece and piece != ".":
            parts.append(piece)
    return "/".join(parts)


def find(root, head_sha, doc_paths, diff_text_by_file):
    """Missing cited paths for the changed ``doc_paths``. Never raises:
    a failure returns ``[]``."""
    from . import findings as findings_mod

    try:
        added_by_doc = {}
        for path in doc_paths:
            added = findings_mod._added_line_map(
                diff_text_by_file.get(path) or "")
            if added:
                added_by_doc[path] = added
        if not added_by_doc:
            return []
        files, folders = head_tree(root, head_sha)
        return missing_refs(added_by_doc, files, folders)
    except Exception:
        return []
