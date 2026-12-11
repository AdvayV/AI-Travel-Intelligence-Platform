"""Per-request stage timings for the RAG and booking pipeline.

Usage:
    with request_timer() as timer:
        with stage("retrieval.vector_search"):
            ...
    timer.summary()  # {"total_ms": ..., "stages": {"retrieval.vector_search": {"ms": ..., "calls": 1}}}

Stage names are dotted, so "retrieval" includes "retrieval.graph.*". When work runs in
parallel the stage times add up to more than the wall-clock total; `total_ms` is the
wall-clock time the caller actually waited.
"""
import contextvars
import threading
import time
from contextlib import contextmanager

_current = contextvars.ContextVar("stage_timer", default=None)


class StageTimer:
    def __init__(self):
        self._lock = threading.Lock()
        self._started = time.perf_counter()
        self.stages: dict[str, dict] = {}

    @contextmanager
    def stage(self, name: str):
        started = time.perf_counter()
        try:
            yield
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            with self._lock:
                entry = self.stages.setdefault(name, {"ms": 0.0, "calls": 0})
                entry["ms"] += elapsed
                entry["calls"] += 1

    def summary(self) -> dict:
        with self._lock:
            stages = {name: {"ms": round(entry["ms"], 1), "calls": entry["calls"]}
                      for name, entry in self.stages.items()}
        return {"total_ms": round((time.perf_counter() - self._started) * 1000, 1), "stages": stages}


@contextmanager
def request_timer():
    """Start timing a request, or join the timer of the request already in progress."""
    existing = _current.get()
    if existing is not None:
        yield existing
        return
    timer = StageTimer()
    token = _current.set(timer)
    try:
        yield timer
    finally:
        _current.reset(token)


@contextmanager
def stage(name: str):
    """Time a block against the active request timer; a no-op outside a request."""
    timer = _current.get()
    if timer is None:
        yield
        return
    with timer.stage(name):
        yield


def submit(executor, fn, *args, **kwargs):
    """Submit work to a thread pool while keeping the caller's timer (context) attached."""
    context = contextvars.copy_context()
    return executor.submit(context.run, fn, *args, **kwargs)
