"""Background processing: ThreadPoolExecutor + per-sender FIFO.

Events of one sender run one at a time, in arrival order (a per-sender lock alone would not
guarantee FIFO). Different senders run in parallel up to `max_workers`.
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

log = logging.getLogger(__name__)


class SenderDispatcher:
    def __init__(self, handler: Callable[[Any], None], max_workers: int = 8):
        self._handler = handler
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="vcute-worker")
        self._queues: dict[str, deque] = {}
        self._lock = threading.Lock()
        self._idle = threading.Condition(self._lock)
        self._pending = 0
        self._closed = False

    def submit(self, sender: str, event: Any) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("dispatcher is shut down")
            self._pending += 1
            queue = self._queues.get(sender)
            start = queue is None
            if start:
                queue = self._queues[sender] = deque()
            queue.append(event)
        if start:
            self._pool.submit(self._drain, sender)

    def _drain(self, sender: str) -> None:
        while True:
            with self._lock:
                queue = self._queues[sender]
                if not queue:
                    del self._queues[sender]
                    return
                event = queue.popleft()
            try:
                self._handler(event)
            except Exception:  # one bad event must not stop the sender's queue
                log.exception("event handler failed")
            finally:
                with self._lock:
                    self._pending -= 1
                    if self._pending == 0:
                        self._idle.notify_all()

    @property
    def pending(self) -> int:
        with self._lock:
            return self._pending

    def wait_idle(self, timeout: float = 10.0) -> bool:
        with self._lock:
            return self._idle.wait_for(lambda: self._pending == 0, timeout=timeout)

    def shutdown(self, wait: bool = True, timeout: float = 30.0) -> None:
        """Stop accepting events and (optionally) drain what is queued - used on SIGTERM."""
        with self._lock:
            self._closed = True
        if wait:
            self.wait_idle(timeout)
        self._pool.shutdown(wait=wait)
