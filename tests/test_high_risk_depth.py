"""B28: declared pins that high-risk files keep depth "deep" in every mode and scope.

These tests pin behaviour that already holds at 1590fca and change no
production code: depth is decided in one place
(radarhound/router.py:417) as ``"deep" if (high_non_doc or
code_lines > deep_line) else "light"``, and neither ``report_mode``
(B20, findings filter only) nor the scope shape (``mr`` / ``latest``
only changes which files are in ``scope.files``) relaxes it. They are
green at 1590fca on purpose.
"""

import dataclasses
import unittest

from radarhound import config as config_mod
from radarhound import router as router_mod
from radarhound.scope import ChangedFile, Scope


HIGH_RISK_FILE = "app/src/main/java/x/sync/Foo.kt"
CONTROL_FILE = "app/src/main/java/x/ui/Bar.kt"

ROUTER_MODES = ("docs", "a", "b")
REPORT_MODES = ("hound", "scout")


def _scope_with(*files):
    """Same shape as tests/test_mr_context.py:60."""
    return Scope(
        base_sha="b" * 40,
        head_sha="h" * 40,
        range_from="b" * 40,
        files=list(files),
        incremental=False,
    )


def _cfg(report_mode, router_mode):
    """Default config plus high-risk glob, mirroring tests/test_mr_context.py:320-347.

    ``default_config().high_risk`` is ``[]``, so set
    ``high_risk=["**/sync/**"]`` here; ``report_mode`` (B20) and
    ``router`` are set as plain config attributes. For router ``"b"``
    the pin asserts on ``router.decide``, whose ``.depth`` the
    ``"b"`` path in review.py:1460 copies back over the classifier
    decision.
    """
    return dataclasses.replace(
        config_mod.default_config(),
        high_risk=["**/sync/**"],
        report_mode=report_mode,
        router=router_mode,
    )


def _one_line(path):
    return ChangedFile(path=path, added=1, deleted=0, status="M")


class HighRiskDepthPinTest(unittest.TestCase):
    def test_high_risk_one_line_is_deep_in_every_mode(self):
        scope = _scope_with(_one_line(HIGH_RISK_FILE),
                            _one_line(CONTROL_FILE))
        for report_mode in REPORT_MODES:
            for router_mode in ROUTER_MODES:
                with self.subTest(report_mode=report_mode,
                                  router_mode=router_mode):
                    cfg = _cfg(report_mode, router_mode)
                    self.assertEqual(
                        router_mod.decide(scope, cfg).depth, "deep")

    def test_high_risk_latest_shape_single_file_is_deep(self):
        scope = _scope_with(_one_line(HIGH_RISK_FILE))
        for report_mode in REPORT_MODES:
            for router_mode in ROUTER_MODES:
                with self.subTest(report_mode=report_mode,
                                  router_mode=router_mode):
                    cfg = _cfg(report_mode, router_mode)
                    self.assertEqual(
                        router_mod.decide(scope, cfg).depth, "deep")

    def test_non_high_risk_one_line_is_light(self):
        scope = _scope_with(_one_line(CONTROL_FILE))
        for report_mode in REPORT_MODES:
            for router_mode in ROUTER_MODES:
                with self.subTest(report_mode=report_mode,
                                  router_mode=router_mode):
                    cfg = _cfg(report_mode, router_mode)
                    self.assertEqual(
                        router_mod.decide(scope, cfg).depth, "light")


if __name__ == "__main__":
    unittest.main()
