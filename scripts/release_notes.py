"""Print the CHANGELOG.md section of one version, for a GitHub release.

    python scripts/release_notes.py 0.1.3 > notes.md

Exits 1 when the changelog has no section for that version.
"""

from __future__ import annotations

import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"


def section(text, version):
    """The body of ``## [version] - date`` up to the next heading of that
    level, without the heading itself; None when there is no such section.
    """
    version = version.lstrip("v")
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.startswith("## [%s]" % version):
            start = index + 1
            break
    if start is None:
        return None
    body = []
    for line in lines[start:]:
        # The next release, or the link list at the end of the file.
        if line.startswith("## ") or line.startswith("[") and "]: " in line:
            break
        body.append(line)
    return "\n".join(body).strip() + "\n"


def main(argv):
    if len(argv) != 1:
        print("usage: release_notes.py <version>", file=sys.stderr)
        return 2
    notes = section(CHANGELOG.read_text(encoding="utf-8"), argv[0])
    if notes is None or not notes.strip():
        print("CHANGELOG.md has no section for %s" % argv[0], file=sys.stderr)
        return 1
    sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
