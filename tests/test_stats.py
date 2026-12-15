"""Unit tests for online statistics, LRU dedup cache, and velocity trackers."""

from __future__ import annotations

import math
import statistics

import pytest

from jsonl_anomaly_guard.stats import (
    BoundedIdCache,
    NumericFieldTracker,
    RollingIQR,
    VelocityTracker,
    WelfordStats,
)


def test_welford_matches_stdlib_mean_and_stdev() -> None:
    samples = [10.5, 12.0, 9.8, 11.2, 10.1, 13.4, 8.9, 10.7, 11.5, 10.3]
    stats = WelfordStats()
    for val in samples:
        stats.update(val)

    assert stats.count == len(samples)
    assert math.isclose(stats.mean, statistics.mean(samples), rel_tol=1e-9)
    assert math.isclose(stats.variance, statistics.variance(samples), rel_tol=1e-9)
    assert math.isclose(stats.stddev, statistics.stdev(samples), rel_tol=1e-9)
    assert stats.min_value == min(samples)
    assert stats.max_value == max(samples)

    expected_z = (25.0 - statistics.mean(samples)) / statistics.stdev(samples)
    assert math.isclose(stats.zscore(25.0) or 0.0, expected_z, rel_tol=1e-9)


def test_welford_constant_series_zscore() -> None:
    stats = WelfordStats()
    assert stats.zscore(5.0) is None
    for _ in range(10):
        stats.update(5.0)

    assert stats.stddev == 0.0
    assert stats.zscore(5.0) == 0.0
    assert math.isinf(stats.zscore(6.0) or 0.0)
    assert (stats.zscore(6.0) or 0.0) > 0
    assert (stats.zscore(4.0) or 0.0) < 0


def test_rolling_iqr_quartiles_and_fences() -> None:
    iqr = RollingIQR(window_size=16)
    for val in [10, 12, 14, 15, 16, 18, 20, 22]:
        iqr.update(float(val))

    quartiles = iqr.quartiles()
    assert quartiles is not None
    q1, med, q3 = quartiles
    assert math.isclose(q1, 13.5, rel_tol=1e-9)
    assert math.isclose(med, 15.5, rel_tol=1e-9)
    assert math.isclose(q3, 18.5, rel_tol=1e-9)

    inlier = iqr.check_outlier(16.0, multiplier=1.5)
    assert inlier is not None and inlier[0] is False

    outlier = iqr.check_outlier(100.0, multiplier=1.5)
    assert outlier is not None and outlier[0] is True


def test_rolling_iqr_evicts_old_window_values() -> None:
    iqr = RollingIQR(window_size=8)
    for _ in range(8):
        iqr.update(10.0)
    for val in [100.0, 102.0, 104.0, 106.0, 108.0, 110.0, 112.0, 114.0]:
        iqr.update(val)

    assert iqr.count == 8
    qs = iqr.quartiles()
    assert qs is not None
    assert qs[0] >= 100.0


def test_numeric_field_tracker_summary() -> None:
    tracker = NumericFieldTracker(iqr_window_size=16)
    assert tracker.summary() == {"count": 0}
    for val in [1.0, 2.0, 3.0, 4.0, 5.0]:
        tracker.update(val)
    summary = tracker.summary()
    assert summary["count"] == 5
    assert summary["mean"] == 3.0
    assert summary["median"] == 3.0
    assert summary["min"] == 1.0
    assert summary["max"] == 5.0


def test_bounded_id_cache_lru_and_ttl() -> None:
    cache = BoundedIdCache(max_size=2, ttl_seconds=10.0)
    assert cache.check_and_record("id1", 1, timestamp=100.0) == (False, None)
    assert cache.check_and_record("id1", 2, timestamp=105.0) == (True, 1)
    # Expired after TTL (> 10s since first_ts=100.0)
    assert cache.check_and_record("id1", 3, timestamp=111.0) == (False, None)
    assert cache.check_and_record("id2", 4, timestamp=112.0) == (False, None)
    assert cache.check_and_record("id3", 5, timestamp=113.0) == (False, None)
    assert len(cache) == 2
    # id1 was evicted by LRU
    assert cache.check_and_record("id1", 6, timestamp=114.0) == (False, None)


def test_velocity_tracker_rolling_window_and_expiry() -> None:
    tracker = VelocityTracker(window_seconds=10.0, max_events=3, max_entities=100)
    assert tracker.record("u1", 100.0) == (False, 1)
    assert tracker.record("u1", 102.0) == (False, 2)
    assert tracker.record("u1", 104.0) == (False, 3)
    assert tracker.record("u1", 106.0) == (True, 4)
    # Advance past expiry of 100.0, 102.0, 104.0 -> only 106.0 + 115.0 remain
    assert tracker.record("u1", 115.0) == (False, 2)


def test_velocity_tracker_bounds_entities_and_buckets() -> None:
    tracker = VelocityTracker(
        window_seconds=60.0,
        max_events=5,
        max_entities=3,
        max_buckets_per_entity=8,
    )
    for i in range(20):
        exceeded, count = tracker.record("burst_user", 1000.0 + i * 0.1)
        assert count == i + 1
        assert exceeded is (count > 5)

    for entity_idx in range(10):
        tracker.record(f"ent_{entity_idx}", 2000.0)
    assert tracker.tracked_entities() == 3


def test_velocity_tracker_out_of_order_ancient_event_does_not_inflate_window() -> None:
    tracker = VelocityTracker(window_seconds=10.0, max_events=2)
    assert tracker.record("u1", 100.0) == (False, 1)
    assert tracker.record("u1", 105.0) == (False, 2)
    # Ancient out-of-order event outside [95.0, 105.0]
    assert tracker.record("u1", 50.0) == (False, 2)
    # In-window out-of-order event inside [95.0, 105.0]
    assert tracker.record("u1", 102.0) == (True, 3)


def test_stats_validation_errors() -> None:
    with pytest.raises(ValueError):
        RollingIQR(window_size=2)
    with pytest.raises(ValueError):
        BoundedIdCache(max_size=0)
    with pytest.raises(ValueError):
        BoundedIdCache(max_size=10, ttl_seconds=-1.0)
    with pytest.raises(ValueError):
        VelocityTracker(window_seconds=0.0)
