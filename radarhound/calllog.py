"""Call log: one JSON line per engine call in ``calls.jsonl`` (B1a)."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

_LOCK = threading.Lock()


def record(
    calls_file,
    *,
    engine,
    model,
    effort,
    tools,
    seconds,
    rc,
    task_chars,
    answer_chars,
    review_id,
    pass_name,
    stage=None,
    usage=None,
    parsed=None,
    error=None,
):
    """Append one JSON line for an engine call. Returns the entry dict.

    ``usage`` is the :class:`EngineResult` usage dict (``input``,
    ``output``, ``cache_read``, ``cache_write``, ``cost_usd``, any may
    be absent); when a dict, the present keys are stored as
    ``in_tokens``, ``out_tokens``, ``cache_read_tokens``,
    ``cache_write_tokens``, ``cost_usd``. With None the entry keys are
    exactly today's. ``parsed`` (when not None) says whether the answer
    could be read; an answer that exited 0 with text can still be unusable.
    """
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "engine": engine,
        "model": model,
        "effort": effort,
        "tools": tools,
        "seconds": seconds,
        "rc": rc,
        "task_chars": task_chars,
        "answer_chars": answer_chars,
        "review_id": review_id,
        "pass": pass_name,
    }
    if stage is not None:
        entry["stage"] = stage
    if parsed is not None:
        entry["parsed"] = bool(parsed)
    if error:
        entry["error"] = str(error)
    if isinstance(usage, dict):
        if "input" in usage:
            entry["in_tokens"] = usage["input"]
        if "output" in usage:
            entry["out_tokens"] = usage["output"]
        if "cache_read" in usage:
            entry["cache_read_tokens"] = usage["cache_read"]
        if "cache_write" in usage:
            entry["cache_write_tokens"] = usage["cache_write"]
        if "cost_usd" in usage:
            entry["cost_usd"] = usage["cost_usd"]
    path = Path(calls_file)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
    return entry
