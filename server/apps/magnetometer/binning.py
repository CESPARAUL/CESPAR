"""Turning raw ~8s magnetometer samples into chart points. Shared by the
API views and by ingest, which keeps hourly averages up to date."""
from statistics import median

RESOLUTION_MINUTES = {"minute": 1, "hour": 60, "day": 24 * 60}


def despike_and_bin(readings, field_names=("x", "y", "z", "f")):
    """Group raw ~8s samples into 1-minute means for the chart, rejecting
    outliers within each minute first via a median-absolute-deviation
    threshold — the same style of despiking the station's own analysis
    scripts use, since raw samples are too spiky to plot directly."""
    buckets = {}
    for reading in readings:
        key = reading.timestamp.replace(second=0, microsecond=0)
        buckets.setdefault(key, []).append(reading)

    points = []
    for key in sorted(buckets):
        group = buckets[key]
        point = {"timestamp": key}
        for field in field_names:
            values = [getattr(r, field) for r in group]
            mid = median(values)
            mad = median([abs(v - mid) for v in values]) * 1.4826 or 1.0
            kept = [v for v in values if abs(v - mid) <= 3 * mad] or values
            point[field] = sum(kept) / len(kept)
        points.append(point)
    return points


def aggregate_points(points, minutes):
    """Average already-despiked minute points into UTC-aligned windows."""
    if minutes == 1:
        return points
    buckets = {}
    for point in points:
        timestamp = point["timestamp"]
        key = timestamp.replace(minute=timestamp.minute - timestamp.minute % minutes, second=0, microsecond=0)
        if minutes == 24 * 60:
            key = key.replace(hour=0, minute=0)
        buckets.setdefault(key, []).append(point)
    return [
        {"timestamp": key, **{field: sum(p[field] for p in group) / len(group) for field in ("x", "y", "z", "f")}}
        for key, group in sorted(buckets.items())
    ]


SPIKE_SIDE = 5  # minutes compared on each side of a point
SPIKE_K = 5  # how many robust standard deviations make a spike
SPIKE_FLOOR_NT = 2.0  # never call a change under ~2 nT x K a spike


def remove_spikes(points, field_names=("x", "y", "z", "f")):
    """Second cleaning pass, across minutes: a minute that jumps away from
    BOTH the 5 minutes before it and the 5 after it, in the same direction,
    is a spike (someone near the sensor, an interference burst) and is
    replaced by the level around it. A real step, like a storm's sudden
    onset, stays at its new level afterwards, so it agrees with one side
    and is kept. Spikes up to ~3 minutes wide are caught. Changes values
    in place and returns the list."""
    n = len(points)
    if n < 3:
        return points
    times = [p["timestamp"] for p in points]
    for field in field_names:
        values = [p[field] for p in points]
        cleaned = list(values)
        for i in range(n):
            # Neighbours within the time window only, so a gap in the data
            # never compares this minute with readings hours away.
            left = [values[j] for j in range(max(0, i - SPIKE_SIDE), i)
                    if (times[i] - times[j]).total_seconds() <= SPIKE_SIDE * 60 + 30]
            right = [values[j] for j in range(i + 1, min(n, i + 1 + SPIKE_SIDE))
                     if (times[j] - times[i]).total_seconds() <= SPIKE_SIDE * 60 + 30]
            if len(left) < 2 or len(right) < 2:
                continue
            lm, rm = median(left), median(right)
            around = left + right
            mid = median(around)
            scale = max(median([abs(v - mid) for v in around]) * 1.4826, SPIKE_FLOOR_NT)
            dl, dr = values[i] - lm, values[i] - rm
            if abs(dl) > SPIKE_K * scale and abs(dr) > SPIKE_K * scale and (dl > 0) == (dr > 0):
                cleaned[i] = (lm + rm) / 2
        for p, v in zip(points, cleaned):
            p[field] = v
    return points


def stream_points(queryset):
    """despike_and_bin(list(queryset)) then remove_spikes, but streams rows so
    a months-long range (admins' "All") doesn't hold every raw reading in
    memory at once - only one minute of samples at a time."""

    class _Row:
        __slots__ = ("timestamp", "x", "y", "z", "f")

    points, bucket, key = [], [], None
    rows = queryset.order_by("timestamp").values_list("timestamp", "x", "y", "z", "f").iterator(chunk_size=5000)
    for timestamp, x, y, z, f in rows:
        minute = timestamp.replace(second=0, microsecond=0)
        if key is not None and minute != key:
            points.extend(despike_and_bin(bucket))
            bucket = []
        key = minute
        row = _Row()
        row.timestamp, row.x, row.y, row.z, row.f = timestamp, x, y, z, f
        bucket.append(row)
    if bucket:
        points.extend(despike_and_bin(bucket))
    return remove_spikes(points)
