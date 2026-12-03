"""Notice when the computer slept while a review ran.

A sleeping computer freezes the review. On wake every running engine call
is past its timeout and is stopped, and the report then reads as engine
failures or a spent time budget. :class:`SleepWatch` lets the report say
what really happened.

A background thread wakes every few seconds and reads the wall clock. A
gap between two wake-ups far longer than the interval means the process
did not run in between: the computer slept (or the process was
suspended). Clocks that stop during sleep cannot show this on every
system, so the wall clock is compared with the wake-up interval instead.
"""

from __future__ import annotations

import threading
import time

INTERVAL_S = 5.0
# A late wake-up under heavy load is not a sleep; a gap this much longer
# than the interval is.
THRESHOLD_S = 30.0


class SleepWatch:
    """Context manager that adds up the time the process did not run."""

    def __init__(self, interval=INTERVAL_S, threshold=THRESHOLD_S,
                 clock=time.time):
        self.interval = float(interval)
        self.threshold = float(threshold)
        self._clock = clock
        self._last = None
        self._slept = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def tick(self):
        """Read the clock once and count the gap since the last read."""
        now = self._clock()
        with self._lock:
            if self._last is not None:
                gap = now - self._last - self.interval
                if gap > self.threshold:
                    self._slept += gap
            self._last = now

    def slept_seconds(self):
        """Seconds the process did not run so far, including a gap that
        ends right now."""
        self.tick_if_due()
        with self._lock:
            return self._slept

    def tick_if_due(self):
        """Count a gap the thread has not seen yet (it may still be
        waking up when the review asks)."""
        now = self._clock()
        with self._lock:
            if self._last is None:
                return
            gap = now - self._last - self.interval
            if gap > self.threshold:
                self._slept += gap
                self._last = now

    def _run(self):
        while not self._stop.wait(self.interval):
            self.tick()

    def __enter__(self):
        self.tick()
        self._thread = threading.Thread(
            target=self._run, name="rh-sleepwatch", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2)
        return False


def minutes_text(seconds):
    """``"about 12 minutes"`` for a slept time, or None under a minute."""
    try:
        minutes = int(round(float(seconds) / 60.0))
    except (TypeError, ValueError):
        return None
    if minutes < 1:
        return None
    return "about %d minute%s" % (minutes, "" if minutes == 1 else "s")


__all__ = ["SleepWatch", "minutes_text"]
