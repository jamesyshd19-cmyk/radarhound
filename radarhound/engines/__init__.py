"""Engines: adapter protocol, registry, and command templates (B1b).

B1a shipped only the :class:`Engine` protocol and the fake engine. B1b
adds command-template engines (see :mod:`radarhound.engines.template`):
every real CLI (muse, opencode, claude, agy, codex, gemini, qwen, kilo)
runs from its shipped argv template, overridable key-by-key under
``[engines.<name>]`` in ``config.toml``. Every engine call goes through
``calllog.record`` (recorded by the orchestration layer, which owns the
calls file and review id).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass
class EngineResult:
    text: str
    seconds: float = 0.0
    rc: int = 0
    stderr_tail: str = ""
    usage: dict | None = None


class Engine(Protocol):
    """One model-CLI adapter."""

    name: str

    def run(
        self,
        task: str,
        workdir: Path,
        tools: str,
        model: str | None,
        effort: str | None,
        task_name: str | None = None,
    ) -> EngineResult:
        """Run the engine on ``task`` in ``workdir`` and return the result."""
        ...  # pragma: no cover - protocol


#: Test registry: ``register(name, engine)`` installs an instance that
#: :func:`get_engine` returns for ``name`` (B2: tests install a
#: FakeEngine under "opencode" or any configured name).
_REGISTRY = {}


def register(name, engine):
    """Install ``engine`` under ``name`` for :func:`get_engine`."""
    _REGISTRY[name] = engine
    return engine


def unregister(name):
    """Remove a :func:`register` entry (missing names are ignored)."""
    _REGISTRY.pop(name, None)


def get_engine(name, cfg=None, timeout_s=None):
    """Return the engine adapter called ``name``.

    ``"fake"`` gives the B1a fake engine (tests only), unless a test
    registered an instance under that name. Any other name resolves
    through the command-template registry: the merged
    ``[engines.<name>]`` spec from ``cfg`` when present, else the
    shipped default for that engine. Unknown names raise ValueError.
    ``timeout_s`` overrides ``cfg.engine_timeout_s`` when given (B16:
    the doc classifier passes its own timeout).
    """
    if name in _REGISTRY:
        return _REGISTRY[name]
    if name == "fake":
        from .fake import FakeEngine

        return FakeEngine()
    from .template import SHIPPED_ENGINES, TemplateEngine

    spec = None
    if cfg is not None:
        engines = getattr(cfg, "engines", None) or {}
        if name in engines:
            spec = engines[name]
    if spec is None:
        if name not in SHIPPED_ENGINES:
            raise ValueError("unknown engine: %r" % (name,))
        from .template import shipped_default

        spec = shipped_default(name)
    if timeout_s is None:
        timeout = getattr(cfg, "engine_timeout_s", 1500)
    else:
        timeout = timeout_s
    inline_max = getattr(cfg, "inline_max_chars", 30000)
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        timeout = 1500
    try:
        inline_max = int(inline_max)
    except (TypeError, ValueError):
        inline_max = 30000
    return TemplateEngine(
        name, spec, timeout_s=timeout, inline_max_chars=inline_max)


__all__ = ["Engine", "EngineResult", "get_engine", "register", "unregister"]
