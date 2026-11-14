from voice_client.metrics import SessionMetrics


def test_metrics_first_events_and_tail_are_deterministic():
    now = [10.0]
    metrics = SessionMetrics(clock=lambda: now[0])
    assert metrics.summary() == dict(first_result_ms=None, first_commit_ms=None, tail_ms=None)
    now[0] = 10.25
    metrics.result()
    now[0] = 10.50
    metrics.result()
    metrics.committed()
    now[0] = 11.00
    metrics.committed()
    metrics.stopping()
    now[0] = 11.20
    metrics.stopping()
    metrics.finish()
    assert metrics.summary() == dict(first_result_ms=250, first_commit_ms=500, tail_ms=200)
    assert all(isinstance(value, (float, type(None))) for key, value in vars(metrics).items()
               if key != 'clock')


def test_completion_without_stop_has_no_claimed_tail():
    metrics = SessionMetrics(clock=lambda: 1.0)
    metrics.finish()
    assert metrics.summary()['tail_ms'] is None
