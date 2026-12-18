"""Tests that assert the *defining properties*, not just that the code runs.

Every test injects `now` rather than sleeping. A limiter tested with real sleeps
is slow and flaky, and the injected clock lets us assert things about a boundary
crossing that would otherwise be impossible to hit reliably.
"""

from __future__ import annotations

import threading

import pytest

from rate_limiter import FixedWindowCounter, SlidingWindowLog, TokenBucket


# --------------------------------------------------------------------------- #
# Token bucket                                                                 #
# --------------------------------------------------------------------------- #

def test_burst_is_allowed_up_to_capacity():
    b = TokenBucket(rate=10, capacity=5)
    assert [b.allow(now=100.0) for _ in range(5)] == [True] * 5
    assert b.allow(now=100.0) is False


def test_refill_is_proportional_to_elapsed_time():
    b = TokenBucket(rate=10, capacity=10)
    for _ in range(10):
        b.allow(now=0.0)
    assert b.allow(now=0.0) is False

    # 0.25s at 10/s = 2.5 tokens, so exactly two more requests.
    assert b.allow(now=0.25) is True
    assert b.allow(now=0.25) is True
    assert b.allow(now=0.25) is False


def test_tokens_never_exceed_capacity():
    """Idle time must not bank unlimited credit -- otherwise a client silent for
    an hour could flatten you the moment it wakes up."""
    b = TokenBucket(rate=10, capacity=5)
    b.allow(now=0.0)
    assert b.allow(now=10_000.0) is True
    assert sum(b.allow(now=10_000.0) for _ in range(100)) == 4


def test_long_run_average_converges_on_the_configured_rate():
    """The property that actually matters: over a long window, throughput is
    the rate. Deleting the refill cap would still pass the burst tests."""
    b = TokenBucket(rate=100, capacity=10)
    allowed = sum(b.allow(now=t / 1000.0) for t in range(10_000))  # 10s, 1ms apart
    # 10s x 100/s = 1000, plus the initial capacity of 10.
    assert 1000 <= allowed <= 1010


def test_retry_after_is_zero_when_allowed_and_accurate_when_not():
    b = TokenBucket(rate=2, capacity=1)
    assert b.retry_after(now=0.0) == 0.0
    assert b.allow(now=0.0) is True
    assert b.retry_after(now=0.0) == pytest.approx(0.5)


def test_cost_greater_than_one_is_charged_correctly():
    b = TokenBucket(rate=1, capacity=10)
    assert b.allow(cost=7, now=0.0) is True
    assert b.allow(cost=7, now=0.0) is False
    assert b.allow(cost=3, now=0.0) is True


@pytest.mark.parametrize("rate,capacity", [(0, 1), (-1, 1), (1, 0), (1, -5)])
def test_invalid_configuration_is_rejected(rate, capacity):
    with pytest.raises(ValueError):
        TokenBucket(rate=rate, capacity=capacity)


def test_a_cost_above_capacity_is_an_error_not_a_wait():
    """The bucket never holds 5 tokens, so retry_after used to promise 3.0s
    for a request that could never pass."""
    b = TokenBucket(rate=1, capacity=2)
    with pytest.raises(ValueError):
        b.retry_after(cost=5, now=0.0)
    with pytest.raises(ValueError):
        b.allow(cost=5, now=0.0)
    assert b.allow(cost=2, now=0.0) is True   # exactly capacity is fine


def test_reading_tokens_does_not_change_what_allow_decides():
    """Reading `.tokens` refilled against time.monotonic() on a bucket driven
    by injected `now`, so it reported 2 and let the next request through."""
    b = TokenBucket(rate=1, capacity=2)
    assert b.allow(now=0.0) and b.allow(now=0.0)
    assert b.tokens(now=0.0) == 0.0
    assert b.tokens(now=0.25) == pytest.approx(0.25)
    assert b.allow(now=0.5) is False          # half a token is not enough
    assert b.allow(now=1.0) is True


def test_reading_the_sliding_window_count_does_not_evict():
    w = SlidingWindowLog(limit=2, window_s=1.0)
    assert w.allow(now=0.0) and w.allow(now=0.5)
    assert w.count(now=1.2) == 1               # the hit at 0.0 has aged out
    assert w.count(now=0.5) == 2               # and reading did not remove it
    assert w.allow(now=0.9) is False


# --------------------------------------------------------------------------- #
# Sliding window                                                               #
# --------------------------------------------------------------------------- #

def test_sliding_window_enforces_the_limit():
    w = SlidingWindowLog(limit=3, window_s=1.0)
    assert [w.allow(now=0.0) for _ in range(3)] == [True] * 3
    assert w.allow(now=0.0) is False


def test_sliding_window_frees_capacity_as_hits_age_out():
    w = SlidingWindowLog(limit=3, window_s=1.0)
    for t in (0.0, 0.1, 0.2):
        assert w.allow(now=t) is True
    assert w.allow(now=0.5) is False
    # The 0.0 hit leaves the window just after t=1.0.
    assert w.allow(now=1.01) is True


def test_sliding_window_retry_after_points_at_the_oldest_hit():
    w = SlidingWindowLog(limit=1, window_s=2.0)
    w.allow(now=10.0)
    assert w.retry_after(now=10.5) == pytest.approx(1.5)


# --------------------------------------------------------------------------- #
# The boundary burst -- why the fixed window is the wrong default              #
# --------------------------------------------------------------------------- #

def test_fixed_window_allows_double_the_limit_across_a_boundary():
    """This is the flaw, asserted rather than described.

    limit=5/second, yet 10 requests succeed inside ~0.02s because they straddle
    a window boundary."""
    f = FixedWindowCounter(limit=5, window_s=1.0)
    late = sum(f.allow(now=0.99) for _ in range(5))     # end of window 0
    early = sum(f.allow(now=1.001) for _ in range(5))   # start of window 1
    assert late == 5
    assert early == 5
    assert late + early == 10  # 2x the configured limit, ~20ms apart


@pytest.mark.parametrize("limit,window_s", [(0, 1), (1, 0), (-1, 1), (1, -1)])
def test_fixed_window_rejects_invalid_configuration_like_its_siblings(limit, window_s):
    """A zero window used to construct fine and divide by zero on first use."""
    with pytest.raises(ValueError):
        FixedWindowCounter(limit=limit, window_s=window_s)


def test_sliding_window_does_not_have_that_flaw():
    """Same traffic, same limit, correct answer -- this is the reason to pay
    the extra memory."""
    w = SlidingWindowLog(limit=5, window_s=1.0)
    late = sum(w.allow(now=0.99) for _ in range(5))
    early = sum(w.allow(now=1.001) for _ in range(5))
    assert late == 5
    assert early == 0


def test_token_bucket_also_resists_the_boundary_burst():
    b = TokenBucket(rate=5, capacity=5)
    late = sum(b.allow(now=0.99) for _ in range(5))
    early = sum(b.allow(now=1.001) for _ in range(5))
    assert late == 5
    assert early == 0  # only ~0.055 tokens accrued in 11ms


@pytest.mark.parametrize("make", [
    lambda: TokenBucket(rate=1, capacity=100),
    lambda: SlidingWindowLog(limit=100, window_s=60.0),
    lambda: FixedWindowCounter(limit=100, window_s=60.0),
], ids=["token-bucket", "sliding-window", "fixed-window"])
def test_concurrent_requests_never_exceed_the_limit(make):
    """Over-admission is the race a limiter has: two threads both see the last
    token and both spend it. Eight threads fire 1,600 requests at one instant
    and exactly the limit get through. Under the GIL the check and the spend
    happen not to interleave even unlocked, so this bites on free-threaded
    Python (3.13t+), which is where an unlocked limiter really over-admits."""
    limiter = make()
    start = threading.Barrier(8)
    admitted = [0] * 8

    def worker(n: int) -> None:
        start.wait()
        admitted[n] = sum(limiter.allow(now=5.0) for _ in range(200))

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(admitted) == 100
