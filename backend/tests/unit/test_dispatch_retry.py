from unittest.mock import Mock
from redis.exceptions import ConnectionError

import pytest

from app import dispatch, worker


class StopLoop(Exception):
    pass


def test_dispatch_retries_transient_publish_failure(monkeypatch):
    publisher = Mock(side_effect=[ConnectionError(), StopLoop()])
    monkeypatch.setattr(dispatch, "publish_one", publisher)
    monkeypatch.setattr(dispatch, "connect", lambda: object())
    monkeypatch.setattr(dispatch.time, "sleep", lambda _: None)
    with pytest.raises(StopLoop):
        dispatch.main()
    assert publisher.call_count == 2


def test_worker_recovers_on_initial_redis_outage(monkeypatch):
    redis = Mock()
    redis.xgroup_create.side_effect = [ConnectionError(), True]
    redis.xautoclaim.side_effect = StopLoop()
    monkeypatch.setattr(worker, "connect", lambda: redis)
    monkeypatch.setattr(worker.time, "sleep", lambda _: None)
    with pytest.raises(StopLoop):
        worker.main()
    assert redis.xgroup_create.call_count == 2
