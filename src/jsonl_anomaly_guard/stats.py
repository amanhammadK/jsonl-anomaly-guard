"""Bounded-memory online statistics and streaming window trackers."""

from __future__ import annotations

import math
from collections import OrderedDict, deque
from typing import Any


class WelfordStats:
    """O(1)-memory online mean, variance, min, and max tracker (Welford's algorithm)."""

    __slots__ = ("count", "mean", "_m2", "min_value", "max_value")

    def __init__(self) -> None:
        self.count: int = 0
        self.mean: float = 0.0
        self._m2: float = 0.0
        self.min_value: float = math.inf
        self.max_value: float = -math.inf

    def update(self, value: float) -> None:
        """Incorporate a new finite numeric sample."""
        self.count += 1
        delta = value - self.mean
        self.mean += delta / self.count
        delta2 = value - self.mean
        self._m2 += delta * delta2
        if value < self.min_value:
            self.min_value = value
        if value > self.max_value:
            self.max_value = value

    @property
    def variance(self) -> float:
        """Sample variance (ddof=1), or 0.0 when fewer than 2 samples exist."""
        if self.count < 2:
            return 0.0
        return max(0.0, self._m2 / (self.count - 1))

    @property
    def stddev(self) -> float:
        """Sample standard deviation (ddof=1)."""
        return math.sqrt(self.variance)

    def zscore(self, value: float) -> float | None:
        """Return z-score of value against current distribution, or None if undefined."""
        if self.count < 2:
            return None
        sd = self.stddev
        if sd == 0.0:
            if value == self.mean:
                return 0.0
            return math.copysign(math.inf, value - self.mean)
        return (value - self.mean) / sd


def _linear_quantile(sorted_values: list[float], prob: float) -> float:
    """Compute Type-7 linear-interpolated quantile on a non-empty sorted list."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    pos = prob * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_values[lo]
    fraction = pos - lo
    return sorted_values[lo] + fraction * (sorted_values[hi] - sorted_values[lo])


class RollingIQR:
    """Bounded O(1)-memory-per-field rolling window quartile and IQR estimator."""

    __slots__ = ("window_size", "_window")

    def __init__(self, window_size: int = 256) -> None:
        if window_size < 4:
            raise ValueError("window_size must be >= 4")
        self.window_size = window_size
        self._window: deque[float] = deque(maxlen=window_size)

    def update(self, value: float) -> None:
        self._window.append(value)

    @property
    def count(self) -> int:
        return len(self._window)

    def quartiles(self) -> tuple[float, float, float] | None:
        """Return (q1, median, q3) for the current window, or None if < 4 samples."""
        if len(self._window) < 4:
            return None
        ordered = sorted(self._window)
        q1 = _linear_quantile(ordered, 0.25)
        median = _linear_quantile(ordered, 0.50)
        q3 = _linear_quantile(ordered, 0.75)
        return (q1, median, q3)

    def check_outlier(
        self,
        value: float,
        multiplier: float,
    ) -> tuple[bool, dict[str, float]] | None:
        """Evaluate whether value falls outside Tukey fences [Q1 - k*IQR, Q3 + k*IQR]."""
        qs = self.quartiles()
        if qs is None:
            return None
        q1, median, q3 = qs
        iqr = q3 - q1
        lower = q1 - multiplier * iqr
        upper = q3 + multiplier * iqr
        is_out = value < lower or value > upper
        metrics = {
            "q1": round(q1, 6),
            "median": round(median, 6),
            "q3": round(q3, 6),
            "iqr": round(iqr, 6),
            "lower_fence": round(lower, 6),
            "upper_fence": round(upper, 6),
        }
        return (is_out, metrics)


class NumericFieldTracker:
    """Combines Welford online moments and bounded rolling IQR for one numeric field."""

    __slots__ = ("welford", "iqr")

    def __init__(self, iqr_window_size: int = 256) -> None:
        self.welford = WelfordStats()
        self.iqr = RollingIQR(window_size=iqr_window_size)

    def update(self, value: float) -> None:
        self.welford.update(value)
        self.iqr.update(value)

    def summary(self) -> dict[str, Any]:
        """Return serializable statistics for reporting."""
        if self.welford.count == 0:
            return {"count": 0}
        result: dict[str, Any] = {
            "count": self.welford.count,
            "mean": round(self.welford.mean, 6),
            "stddev": round(self.welford.stddev, 6),
            "min": round(self.welford.min_value, 6),
            "max": round(self.welford.max_value, 6),
        }
        qs = self.iqr.quartiles()
        if qs is not None:
            q1, median, q3 = qs
            result["q1"] = round(q1, 6)
            result["median"] = round(median, 6)
            result["q3"] = round(q3, 6)
        return result


class BoundedIdCache:
    """Bounded LRU cache for duplicate idempotency ID detection with optional event-time TTL."""

    def __init__(self, max_size: int = 100_000, ttl_seconds: float | None = None) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be > 0")
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._seen: OrderedDict[str, tuple[int, float | None]] = OrderedDict()

    def check_and_record(
        self,
        event_id: str,
        line_number: int,
        timestamp: float | None = None,
    ) -> tuple[bool, int | None]:
        """Check whether event_id was already seen and record it.

        Returns (is_duplicate, first_seen_line_number).
        """
        existing = self._seen.get(event_id)
        if existing is not None:
            first_line, first_ts = existing
            expired = (
                self.ttl_seconds is not None
                and timestamp is not None
                and first_ts is not None
                and (timestamp - first_ts) > self.ttl_seconds
            )
            if not expired:
                self._seen.move_to_end(event_id)
                return (True, first_line)

        self._seen[event_id] = (line_number, timestamp)
        self._seen.move_to_end(event_id)
        while len(self._seen) > self.max_size:
            self._seen.popitem(last=False)
        return (False, None)

    def __len__(self) -> int:
        return len(self._seen)


class _EntityWindow:
    """Rolling event-time counter with bounded O(1) bucket storage per entity."""

    __slots__ = ("buckets", "total")

    def __init__(self) -> None:
        self.buckets: deque[list[float | int]] = deque()
        self.total: int = 0


class VelocityTracker:
    """Tracks per-entity event rates over a rolling time window with bounded memory."""

    def __init__(
        self,
        window_seconds: float = 60.0,
        max_events: int = 10,
        max_entities: int = 50_000,
        max_buckets_per_entity: int = 512,
    ) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        if max_events < 1:
            raise ValueError("max_events must be >= 1")
        if max_entities < 1:
            raise ValueError("max_entities must be >= 1")
        self.window_seconds = window_seconds
        self.max_events = max_events
        self.max_entities = max_entities
        self.max_buckets_per_entity = max_buckets_per_entity
        self._windows: OrderedDict[str, _EntityWindow] = OrderedDict()

    def record(self, entity: str, timestamp: float) -> tuple[bool, int]:
        """Record an event for entity at timestamp.

        Returns (exceeded_threshold, current_window_count).
        """
        win = self._windows.get(entity)
        if win is None:
            win = _EntityWindow()
            self._windows[entity] = win
            while len(self._windows) > self.max_entities:
                self._windows.popitem(last=False)
        else:
            self._windows.move_to_end(entity)

        reference_ts = timestamp
        if win.buckets and float(win.buckets[-1][0]) > reference_ts:
            reference_ts = float(win.buckets[-1][0])
        cutoff = reference_ts - self.window_seconds
        while win.buckets and float(win.buckets[0][0]) < cutoff:
            _, expired_count = win.buckets.popleft()
            win.total -= int(expired_count)

        # Insert timestamp maintaining monotonic order within the window, coalescing duplicates.
        if not win.buckets or timestamp > float(win.buckets[-1][0]):
            win.buckets.append([timestamp, 1])
        elif timestamp == float(win.buckets[-1][0]):
            win.buckets[-1][1] = int(win.buckets[-1][1]) + 1
        elif timestamp >= cutoff:
            inserted = False
            for bucket in win.buckets:
                if float(bucket[0]) == timestamp:
                    bucket[1] = int(bucket[1]) + 1
                    inserted = True
                    break
            if not inserted:
                items = list(win.buckets)
                items.append([timestamp, 1])
                items.sort(key=lambda pair: float(pair[0]))
                win.buckets = deque(items)
        else:
            return (False, win.total)

        win.total += 1

        # Keep strict O(1) memory per entity even under extreme bursts.
        while len(win.buckets) > self.max_buckets_per_entity:
            oldest = win.buckets.popleft()
            win.buckets[0][1] = int(win.buckets[0][1]) + int(oldest[1])

        return (win.total > self.max_events, win.total)

    def tracked_entities(self) -> int:
        return len(self._windows)
