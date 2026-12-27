"""The background history logger."""
import time

import logger


def test_stop_does_not_wait_for_the_next_poll(monkeypatch):
    rows = []
    monkeypatch.setattr(logger, "log_presence", lambda *args: rows.append(args))
    polling = logger.PollingLogger()
    polling.start()
    deadline = time.time() + 2
    while not rows and time.time() < deadline:
        time.sleep(0.01)

    started = time.time()
    polling.stop()

    assert len(rows) == 1
    assert time.time() - started < 1
    assert not polling.thread.is_alive()
