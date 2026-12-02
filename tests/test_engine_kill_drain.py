"""A timed-out engine whose child keeps the output pipe open must not hang."""

import subprocess
import sys
import time
import unittest

from radarhound.engines.template import TemplateEngine

# The parent starts a child that inherits stdout and sleeps, then exits at
# once: the pipe stays open after the parent is gone, as it did when a
# killed engine left a child process running.
_PARENT = (
    "import subprocess, sys;"
    "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],"
    " stdout=sys.stdout, stderr=sys.stderr);"
    "print('partial', flush=True)"
)


class DrainAfterKillTest(unittest.TestCase):
    def test_returns_within_the_drain_limit(self):
        proc = subprocess.Popen([sys.executable, "-c", _PARENT],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        proc.wait(timeout=30)
        started = time.monotonic()
        stdout, stderr = TemplateEngine._drain_after_kill(proc, wait_s=2)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(stdout, b"")
        self.assertIn(b"output dropped", stderr)

    def test_a_clean_exit_keeps_its_output(self):
        proc = subprocess.Popen([sys.executable, "-c", "print('done')"],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        stdout, _stderr = TemplateEngine._drain_after_kill(proc, wait_s=10)
        self.assertEqual(stdout.strip(), b"done")


if __name__ == "__main__":
    unittest.main()
