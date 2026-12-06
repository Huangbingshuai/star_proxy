from concurrent.futures import ThreadPoolExecutor

from app.model_rate_limit import RateLimiter


def test_concurrent_requests_share_one_bucket():
    limiter = RateLimiter(clock=lambda: 10.0)
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: limiter.consume(('p', 'k', 'm', 'inference'), 5), range(20)))
    assert sum(allowed for allowed, _ in results) == 5
    assert all(retry == 1 for allowed, retry in results if not allowed)


def test_refill_rate_change_and_distinct_key():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    key = ('p', 'k', 'm', 'inference')
    assert limiter.consume(key, 1)[0]
    assert not limiter.consume(key, 1)[0]
    assert limiter.consume(('p', 'k2', 'm', 'inference'), 1)[0]
    now[0] = 0.5
    assert not limiter.consume(key, 1)[0]
    now[0] = 1.0
    assert limiter.consume(key, 1)[0]
    assert not limiter.consume(key, 10)[0]


def test_inactive_bucket_reclaimed_only_after_refill_and_reset():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0], idle_seconds=0)
    key = ('p', 'k', 'm', 'inference')
    assert limiter.consume(key, 1)[0]
    now[0] = 0.5
    limiter.prune()
    assert not limiter.consume(key, 1)[0]
    now[0] = 2
    limiter.prune()
    assert limiter.consume(key, 1)[0]
    limiter.reset()
    assert limiter.consume(key, 1)[0]


def test_new_process_starts_with_full_bucket():
    key = ('p', 'k', 'm', 'inference')
    first = RateLimiter(clock=lambda: 0.0)
    assert first.consume(key, 1)[0]
    assert not first.consume(key, 1)[0]
    restarted = RateLimiter(clock=lambda: 0.0)
    assert restarted.consume(key, 1)[0]


def test_prune_work_is_bounded_and_eventually_removes_idle_buckets():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0], idle_seconds=1, prune_batch_size=2)
    for index in range(5):
        assert limiter.consume(('p', str(index), 'm', 'inference'), 1)[0]
    now[0] = 2.0
    limiter.prune()
    assert len(limiter._buckets) == 3
    limiter.prune()
    limiter.prune()
    assert not limiter._buckets
