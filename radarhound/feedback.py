"""Feedback: ``rh feedback`` records human verdicts on findings (B2).

``memory/feedback.jsonl``, append-only: ``{ts, kind, fp (or null),
file, title, body, severity, reason, source, lessons, distilled}``.
Kinds: ``accepted`` | ``declined`` | ``miss`` | ``bot_accepted`` |
``bot_declined``. ``fixed`` on the CLI is stored as kind ``accepted``
(the finding's status becomes ``fixed``; ``accept`` sets ``accepted``).

After each command: when the count of items with ``distilled: false``
reaches ``distill_every``, distillation runs.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

FEEDBACK_FILE = "memory/feedback.jsonl"

KINDS = ("accepted", "declined", "miss", "bot_accepted", "bot_declined")
VERBS = ("accept", "decline", "fixed")


def _memory_base(root, memory_dir=None):
    """Return the memory directory for ``root`` (global ``--memory-dir``)."""
    if memory_dir is None:
        return Path(root) / ".radarhound" / "memory"
    candidate = Path(memory_dir)
    if candidate.is_absolute():
        return candidate
    return Path(root) / candidate


def feedback_path(root, memory_dir=None):
    """Return the ``feedback.jsonl`` path for a repo ``root``."""
    return _memory_base(root, memory_dir) / "feedback.jsonl"


def _now():
    return datetime.now(timezone.utc).isoformat()


def load_feedback(root_or_path, memory_dir=None):
    """Load feedback items (``[]`` when missing). Blank lines skipped."""
    candidate = Path(root_or_path)
    if candidate.suffix == ".jsonl" and "feedback" in candidate.name:
        path = candidate
    else:
        path = _memory_base(root_or_path, memory_dir) / "feedback.jsonl"
    if not path.exists():
        return []
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            items.append(record)
    return items


def save_feedback(root_or_path, items, memory_dir=None):
    """Rewrite ``feedback.jsonl`` atomically."""
    import os

    candidate = Path(root_or_path)
    if candidate.suffix == ".jsonl" and "feedback" in candidate.name:
        path = candidate
    else:
        path = _memory_base(root_or_path, memory_dir) / "feedback.jsonl"
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item) + "\n")
    os.replace(tmp, path)
    return path


def append_feedback(root, item, memory_dir=None):
    """Append one feedback item; returns the item."""
    path = feedback_path(root, memory_dir)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(item) + "\n")
    return item


def undistilled_count(root, memory_dir=None):
    """Return the number of feedback items with ``distilled: false``."""
    return sum(
        1 for item in load_feedback(root, memory_dir)
        if not item.get("distilled", False)
    )


def apply_verdict(root, fp, verb, reason="", source=None,
                   memory_dir=None):
    """Apply ``verb`` to finding ``fp``; returns the feedback item.

    Shared path for ``rh feedback`` and GitLab learning: updates the
    finding's status in ``findings.jsonl`` (with a history event),
    appends a feedback item (``source`` defaults to ``"fp:<fp>"``),
    and updates the lessons the finding listed
    (``accept``/``fixed`` -> ``accepted += 1``; ``decline`` ->
    ``declined += 1``). Unknown ``fp`` raises ``KeyError``.
    """
    from . import findings as findings_mod
    from . import lessons as lessons_mod

    if verb not in VERBS:
        raise ValueError("unknown feedback verb: %r" % (verb,))
    store_path = Path(root) / ".radarhound" / "findings.jsonl"
    store = findings_mod.load_store(store_path)
    if fp not in store:
        raise KeyError(fp)
    record = store[fp]
    if verb == "accept":
        status = "accepted"
        kind = "accepted"
    elif verb == "fixed":
        status = "fixed"
        kind = "accepted"
    else:
        status = "declined"
        kind = "declined"
    # #55: a member its group's verdict already gave this status gets no
    # second feedback item: that would count the problem twice.
    _events = record.get("history")
    _last = _events[-1] if isinstance(_events, list) and _events else {}
    if (isinstance(_last, dict) and _last.get("group_head")
            and record.get("status") == status):
        return {"fp": fp, "kind": kind, "status": status,
                "already": "group", "group_head": _last.get("group_head")}
    # A second verdict on the same finding replaces the first: the same
    # kind only updates the status; another kind supersedes the earlier
    # item and takes back its lesson counts.
    _items = load_feedback(root, memory_dir)
    _earlier = [entry for entry in _items
                if isinstance(entry, dict) and entry.get("fp") == fp
                and entry.get("kind") in ("accepted", "declined")
                and not entry.get("superseded")]
    if _earlier and _earlier[-1].get("kind") == kind:
        if record.get("status") == status:
            return {"fp": fp, "kind": kind, "status": status,
                    "already": "same"}
        record["status"] = status
        _history = record.get("history")
        if not isinstance(_history, list):
            _history = []
            record["history"] = _history
        _history.append({"review": "feedback", "event": status})
        findings_mod.save_store(store_path, store)
        return {"fp": fp, "kind": kind, "status": status,
                "already": "updated"}
    _was_distilled = False
    _undo = []
    if _earlier:
        for entry in _earlier:
            _was_distilled = _was_distilled or bool(entry.get("distilled"))
            entry["superseded"] = True
            # A superseded item is never distilled again.
            entry["distilled"] = True
            _undo.append(entry)
        save_feedback(root, _items, memory_dir)
        _field = ("declined" if _earlier[-1].get("kind") == "declined"
                  else "accepted")
        _ids = sorted(set(_earlier[-1].get("lessons") or []))
        if _ids:
            _lessons = lessons_mod.load_lessons(root, memory_dir)
            for _lesson_id in _ids:
                _lesson = lessons_mod.get_lesson(_lessons, _lesson_id)
                if _lesson is None:
                    continue
                try:
                    _lesson[_field] = max(0, int(_lesson.get(_field, 0)) - 1)
                except (TypeError, ValueError):
                    _lesson[_field] = 0
            lessons_mod.save_and_regenerate(root, _lessons, memory_dir)
    record["status"] = status
    history = record.get("history")
    if not isinstance(history, list):
        history = []
        record["history"] = history
    history.append({"review": "feedback", "event": status})
    # A group is one problem: the verdict on its head covers the other
    # members its latest report showed. They get the status only; the
    # feedback item and the lesson counts are recorded once, for the head.
    # A member that already has a verdict of its own keeps it; one whose
    # status came from an earlier verdict on this head follows the new one.
    covered = []
    for member_fp in findings_mod.current_group_members(record):
        member = store.get(member_fp)
        if member_fp == fp or not isinstance(member, dict):
            continue
        if member.get("status", "open") != "open":
            _events = member.get("history")
            _last = _events[-1] if isinstance(_events, list) and _events else {}
            if not (isinstance(_last, dict) and _last.get("group_head") == fp):
                continue
        member["status"] = status
        member_history = member.get("history")
        if not isinstance(member_history, list):
            member_history = []
            member["history"] = member_history
        member_history.append(
            {"review": "feedback", "event": status, "group_head": fp})
        covered.append(member_fp)
    findings_mod.save_store(store_path, store)
    lesson_ids = sorted(set(record.get("lessons") or []))
    item = {
        "ts": _now(),
        "kind": kind,
        "fp": fp,
        "file": record.get("file"),
        "title": record.get("title"),
        "body": record.get("body"),
        "severity": record.get("severity"),
        "reason": reason or "",
        "source": source if source is not None else "fp:%s" % fp,
        "lessons": lesson_ids,
        "distilled": False,
    }
    if covered:
        item["group_members"] = covered
    if _undo:
        item["replaces"] = _undo[-1].get("kind")
        if _was_distilled:
            item["replaced_distilled"] = True
    append_feedback(root, item, memory_dir)
    if lesson_ids:
        field = "declined" if kind == "declined" else "accepted"
        lessons = lessons_mod.load_lessons(root, memory_dir)
        for lesson_id in lesson_ids:
            lesson = lessons_mod.get_lesson(lessons, lesson_id)
            if lesson is None:
                continue
            try:
                lesson[field] = int(lesson.get(field, 0)) + 1
            except (TypeError, ValueError):
                lesson[field] = 1
        lessons_mod.check_retirement(lessons)
        lessons_mod.save_and_regenerate(root, lessons, memory_dir)
    return item


def record_feedback(root, fp, verb, reason="", memory_dir=None):
    """Apply ``rh feedback <fp> <verb>``; returns the feedback item.

    Updates the finding's status in ``findings.jsonl`` (with a history
    event), appends a feedback item, and updates the lessons the
    finding listed (``accept``/``fixed`` -> ``accepted += 1``;
    ``decline`` -> ``declined += 1``). Unknown ``fp`` exits 2 naming it.
    """
    from . import findings as findings_mod
    from . import lessons as lessons_mod

    if verb not in VERBS:
        print("radarhound: unknown feedback verb: %r" % (verb,),
              file=sys.stderr)
        raise SystemExit(2)
    try:
        item = apply_verdict(root, fp, verb, reason, memory_dir=memory_dir)
    except KeyError:
        print("radarhound: unknown finding: %s" % fp, file=sys.stderr)
        raise SystemExit(2)
    summary = maybe_distill(root, memory_dir=memory_dir)
    if isinstance(summary, dict) and int(summary.get("failed", 0)) > 0:
        raise SystemExit(4)
    return item


def record_miss(root, file, title, body="", severity="Major",
                memory_dir=None):
    """Append a ``miss`` item (a defect a human found that RH did not)."""
    item = {
        "ts": _now(),
        "kind": "miss",
        "fp": None,
        "file": file,
        "title": title,
        "body": body or "",
        "severity": severity or "Major",
        "reason": "",
        "source": "manual",
        "lessons": [],
        "distilled": False,
    }
    append_feedback(root, item, memory_dir)
    summary = maybe_distill(root, memory_dir=memory_dir)
    if isinstance(summary, dict) and int(summary.get("failed", 0)) > 0:
        raise SystemExit(4)
    return item


def record_imported(root, item, memory_dir=None):
    """Append a pre-built feedback item (import/GitLab path)."""
    append_feedback(root, item, memory_dir)
    return item


def maybe_distill(root, cfg=None, memory_dir=None):
    """Run distillation when undistilled items reach ``distill_every``.

    Returns the distill summary dict when a run happened, else False.
    When the run had failed batches the caller (``rh learn`` / ``rh
    feedback``) exits 4 after printing the summary.
    """
    from . import config as config_mod

    if cfg is None:
        cfg = config_mod.load(root)
    try:
        every = int(getattr(cfg, "distill_every", 5))
    except (TypeError, ValueError):
        every = 5
    if every <= 0:
        return False
    if undistilled_count(root, memory_dir) < every:
        return False
    from . import distill as distill_mod

    summary = distill_mod.run_distillation(root, cfg, memory_dir=memory_dir)
    return summary


def mark_finding(root, fp, status, review="feedback"):
    """Set a finding's status with a history event; returns the record.

    Used by GitLab learning (review bot/team agreement on a paired
    finding). Unknown ``fp`` raises ``KeyError``.
    """
    from . import findings as findings_mod

    store_path = Path(root) / ".radarhound" / "findings.jsonl"
    store = findings_mod.load_store(store_path)
    if fp not in store:
        raise KeyError(fp)
    record = store[fp]
    record["status"] = status
    history = record.get("history")
    if not isinstance(history, list):
        history = []
        record["history"] = history
    history.append({"review": review, "event": status})
    findings_mod.save_store(store_path, store)
    return record


__all__ = [
    "FEEDBACK_FILE",
    "KINDS",
    "VERBS",
    "append_feedback",
    "apply_verdict",
    "feedback_path",
    "load_feedback",
    "mark_finding",
    "maybe_distill",
    "record_feedback",
    "record_imported",
    "record_miss",
    "save_feedback",
    "undistilled_count",
]
