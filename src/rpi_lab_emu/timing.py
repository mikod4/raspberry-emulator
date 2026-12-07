"""Real-time scheduler used for stimuli (bounce, encoder edges, conversions)."""
import heapq
import itertools
import threading
import time


class Scheduler:
    def __init__(self):
        self._stopped = False
        self._heap = []
        self._seq = itertools.count()
        self._cv = threading.Condition()
        self._thread = threading.Thread(target=self._run, name="rpi-emu-scheduler", daemon=True)
        self._thread.start()

    def at(self, when, fn, *args):
        with self._cv:
            heapq.heappush(self._heap, (when, next(self._seq), fn, args))
            self._cv.notify()

    def after(self, delay, fn, *args):
        self.at(time.monotonic() + delay, fn, *args)

    def clear(self):
        with self._cv:
            self._heap.clear()

    def idle(self):
        with self._cv:
            return not self._heap

    def stop(self):
        with self._cv:
            self._stopped = True
            self._heap.clear()
            self._cv.notify()

    def _run(self):
        while not self._stopped:
            with self._cv:
                while not self._heap and not self._stopped:
                    self._cv.wait()
                if self._stopped:
                    return
                when, _, fn, args = self._heap[0]
                now = time.monotonic()
                if when - now > 0.02:
                    self._cv.wait(when - now - 0.015)   # coarse wait; new earlier items wake it
                    continue
                if when > now:
                    pass  # fall through to a precise wait outside the lock
                else:
                    heapq.heappop(self._heap)
                    item = (fn, args)
                    when = None
            if when is not None:
                rest = when - time.monotonic()
                if rest > 0.0006:
                    time.sleep(rest - 0.0005)        # time.sleep is high-resolution (also Windows 3.11+)
                while time.monotonic() < when:
                    time.sleep(0)
                continue
            try:
                item[0](*item[1])
            except Exception as e:  # pragma: no cover - keep the clock alive
                import traceback
                traceback.print_exc()
