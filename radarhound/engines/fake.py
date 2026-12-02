"""Fake engine: canned answers for tests (B1a, extended in B2).

Returns canned text from a dict (``{task: text}``, with ``"*"`` as the
fallback key; a non-``"*"`` key that is a substring of the task also
matches) or from a callable
``fn(task, workdir, tools, model, effort) -> text``. Records every call
in ``self.calls`` and, when ``calls_file`` is set, appends one JSON line
per call through ``calllog.record``. ``run()`` accepts ``task_name``
and writes ``<workdir>/.rh/<task_name>`` like the real engines.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from . import EngineResult


class FakeEngine:
    name = "fake"

    def __init__(
        self, responses=None, calls_file=None, review_id="fake", pass_name="fake",
        usage=None,
    ):
        self.responses = responses if responses is not None else {}
        self.calls = []
        self.calls_file = Path(calls_file) if calls_file is not None else None
        self.review_id = review_id
        self.pass_name = pass_name
        self.usage = usage

    def run(self, task, workdir, tools, model=None, effort=None,
            task_name=None):
        from .. import calllog

        try:
            if task_name is None:
                task_name = "task-%s.md" % uuid.uuid4().hex[:12]
            task_dir = Path(workdir) / ".rh"
            task_dir.mkdir(parents=True, exist_ok=True)
            (task_dir / task_name).write_text(task, encoding="utf-8")
        except OSError:
            pass
        started = time.monotonic()
        if callable(self.responses):
            text = self.responses(task, workdir, tools, model, effort)
        elif isinstance(self.responses, dict):
            if task in self.responses:
                text = self.responses[task]
            else:
                text = None
                for key, value in self.responses.items():
                    if key != "*" and isinstance(key, str) and key in task:
                        text = value
                        break
                if text is None:
                    text = self.responses.get("*", "")
        else:
            text = str(self.responses)
        if text is None:
            text = ""
        seconds = time.monotonic() - started
        record = {
            "task": task,
            "workdir": str(workdir),
            "tools": tools,
            "model": model,
            "effort": effort,
            "text": text,
            "seconds": seconds,
            "rc": 0,
        }
        self.calls.append(record)
        if self.calls_file is not None:
            calllog.record(
                self.calls_file,
                engine=self.name,
                model=model,
                effort=effort,
                tools=tools,
                seconds=seconds,
                rc=0,
                task_chars=len(task),
                answer_chars=len(text),
                review_id=self.review_id,
                pass_name=self.pass_name,
                usage=self.usage,
            )
        return EngineResult(
            text=text, seconds=seconds, rc=0, stderr_tail="",
            usage=self.usage)
