import random
import threading
import time

import pytest

from app.core.dispatcher import SenderDispatcher


def test_per_sender_fifo_and_no_overlap():
    seen = {"a": [], "b": []}
    running = {"a": 0, "b": 0}
    overlap = []
    lock = threading.Lock()

    def handler(ev):
        sender, i = ev
        with lock:
            running[sender] += 1
            if running[sender] > 1:
                overlap.append(ev)
        time.sleep(random.uniform(0, 0.005))
        with lock:
            seen[sender].append(i)
            running[sender] -= 1

    d = SenderDispatcher(handler, max_workers=4)
    for i in range(30):
        d.submit("a", ("a", i))
        d.submit("b", ("b", i))
    assert d.wait_idle(10)
    assert seen["a"] == list(range(30)) and seen["b"] == list(range(30))
    assert overlap == []
    d.shutdown()


def test_senders_run_in_parallel():
    started = threading.Barrier(2, timeout=5)
    d = SenderDispatcher(lambda ev: started.wait(), max_workers=2)
    d.submit("a", 1)
    d.submit("b", 2)
    assert d.wait_idle(5)  # would time out if a and b ran one after the other
    d.shutdown()


def test_handler_error_does_not_stop_queue():
    done = []

    def handler(ev):
        if ev == 1:
            raise RuntimeError("boom")
        done.append(ev)

    d = SenderDispatcher(handler)
    for ev in (1, 2, 3):
        d.submit("a", ev)
    assert d.wait_idle(5)
    assert done == [2, 3]
    d.shutdown()


def test_shutdown_drains_then_rejects():
    done = []
    d = SenderDispatcher(lambda ev: (time.sleep(0.05), done.append(ev)))
    for i in range(5):
        d.submit("a", i)
    d.shutdown(wait=True)
    assert done == list(range(5))
    with pytest.raises(RuntimeError):
        d.submit("a", 99)
