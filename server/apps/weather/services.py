"""Ingest and summaries for the weather station.

Every chart point has the same shape whatever the resolution:
timestamp, temp_c, temp_max_c, temp_min_c, humidity, pressure_hpa, rain_mm
(total over the point), rain_rate_max_mm_h, wind_ms (mean), gust_ms (max),
wind_dir_deg (speed-weighted vector mean), solar_wm2, uv_index.
"""
import math
from datetime import timedelta

from django.db import transaction
from django.utils import timezone as dj_timezone

from apps.weather.models import WeatherHourly, WeatherReading
from apps.weather.parser import parse_wlk

POINT_FIELDS = ("temp_c", "temp_max_c", "temp_min_c", "humidity", "pressure_hpa", "rain_mm",
                "rain_rate_max_mm_h", "wind_ms", "gust_ms", "wind_dir_deg", "solar_wm2", "uv_index")
MEAN_FIELDS = ("temp_c", "humidity", "pressure_hpa", "wind_ms", "solar_wm2", "uv_index")


def reading_point(r):
    """A 5-minute record in the common point shape (r: WeatherReading or dict)."""
    get = (lambda k: r[k]) if isinstance(r, dict) else (lambda k: getattr(r, k))
    return {
        "timestamp": get("timestamp"), "minutes": get("interval_min"),
        "temp_c": get("temp_c"),
        "temp_max_c": get("temp_hi_c") if get("temp_hi_c") is not None else get("temp_c"),
        "temp_min_c": get("temp_lo_c") if get("temp_lo_c") is not None else get("temp_c"),
        "humidity": get("humidity"), "pressure_hpa": get("pressure_hpa"), "rain_mm": get("rain_mm") or 0.0,
        "rain_rate_max_mm_h": get("rain_rate_mm_h"), "wind_ms": get("wind_ms"), "gust_ms": get("gust_ms"),
        "wind_dir_deg": get("wind_dir_deg"), "solar_wm2": get("solar_wm2"), "uv_index": get("uv_index"),
    }


def summarize(points, timestamp):
    """Combine points (each with "minutes") into one point for a window."""
    out = {"timestamp": timestamp, "minutes": sum(p["minutes"] for p in points), "readings": len(points)}
    for f in MEAN_FIELDS:
        vals = [(p[f], p["minutes"]) for p in points if p[f] is not None]
        weight = sum(w for _, w in vals)
        out[f] = round(sum(v * w for v, w in vals) / weight, 2) if weight else None
    for f, pick in (("temp_max_c", max), ("temp_min_c", min), ("gust_ms", max), ("rain_rate_max_mm_h", max)):
        vals = [p[f] for p in points if p[f] is not None]
        out[f] = pick(vals) if vals else None
    out["rain_mm"] = round(sum(p["rain_mm"] or 0 for p in points), 3)
    # Wind direction: vector mean weighted by speed (calm readings don't vote).
    east = north = 0.0
    for p in points:
        if p["wind_dir_deg"] is not None and p["wind_ms"]:
            w = p["wind_ms"] * p["minutes"]
            east += w * math.sin(math.radians(p["wind_dir_deg"]))
            north += w * math.cos(math.radians(p["wind_dir_deg"]))
    out["wind_dir_deg"] = round(math.degrees(math.atan2(east, north)) % 360, 1) if east or north else None
    return out


def hour_of(ts):
    """Records are stamped at the end of their interval: the one ending at
    01:00 belongs to the 00:00 hour (and the one ending at midnight to the
    day before), as in WeatherLink's own summaries."""
    return (ts - timedelta(seconds=1)).replace(minute=0, second=0, microsecond=0)


def hourly_points(readings):
    buckets = {}
    for r in readings:
        p = reading_point(r)
        buckets.setdefault(hour_of(p["timestamp"]), []).append(p)
    return [summarize(group, key) for key, group in sorted(buckets.items())]


def daily_points(hourly):
    """hourly: iterable of point dicts (from WeatherHourly rows)."""
    buckets = {}
    for p in hourly:
        buckets.setdefault(p["timestamp"].replace(hour=0), []).append(p)
    return [summarize(group, key) for key, group in sorted(buckets.items())]


def refresh_hourly(start, end):
    lo = hour_of(start)
    hi = hour_of(end) + timedelta(hours=1)
    readings = WeatherReading.objects.filter(timestamp__gt=lo, timestamp__lte=hi).order_by("timestamp")
    rows = [WeatherHourly(**{k: v for k, v in p.items() if k in POINT_FIELDS or k in ("timestamp", "minutes", "readings")})
            for p in hourly_points(readings) if lo <= p["timestamp"] < hi]
    with transaction.atomic():
        WeatherHourly.objects.filter(timestamp__gte=lo, timestamp__lt=hi).delete()
        WeatherHourly.objects.bulk_create(rows, batch_size=1000)


def ingest_import(import_obj):
    """Parse the import's saved .wlk and load new readings. Safe to re-run:
    timestamps already stored are skipped, so a grown month only adds the
    new records."""
    import_obj.file.open("rb")
    try:
        parsed = parse_wlk(import_obj.file.read(), import_obj.month.year, import_obj.month.month)
    finally:
        import_obj.file.close()
    WeatherReading.objects.bulk_create([WeatherReading(source=import_obj, **row) for row in parsed.rows],
                                       ignore_conflicts=True, batch_size=2000)
    span = import_obj.readings.order_by("timestamp").values_list("timestamp", flat=True)
    import_obj.row_count = import_obj.readings.count()
    import_obj.skipped_row_count = parsed.skipped
    import_obj.parsed_at = dj_timezone.now()
    import_obj.first_reading_at = span.first()
    import_obj.last_reading_at = span.last()
    import_obj.save(update_fields=["row_count", "skipped_row_count", "parsed_at", "first_reading_at", "last_reading_at"])
    if import_obj.first_reading_at:
        refresh_hourly(import_obj.first_reading_at, import_obj.last_reading_at)
    return import_obj
