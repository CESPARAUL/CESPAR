from django.utils import timezone as dj_timezone

from datetime import timedelta

from django.db import transaction

from apps.magnetometer.binning import aggregate_points, stream_points
from apps.magnetometer.models import MagnetometerHourly, MagnetometerReading


def refresh_hourly(reading_model, hourly_model, start, end):
    """Recompute the stored hourly averages for every hour touching
    start..end from the raw readings. Takes the models as arguments so the
    migration can backfill with its historical models."""
    lo = start.replace(minute=0, second=0, microsecond=0)
    hi = end.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    minutes = stream_points(reading_model.objects.filter(timestamp__gte=lo, timestamp__lt=hi))
    counts = {}
    for p in minutes:
        key = p["timestamp"].replace(minute=0)
        counts[key] = counts.get(key, 0) + 1
    rows = [
        hourly_model(timestamp=p["timestamp"], x=p["x"], y=p["y"], z=p["z"], f=p["f"],
                     minutes=counts[p["timestamp"]])
        for p in aggregate_points(minutes, 60)
    ]
    with transaction.atomic():
        hourly_model.objects.filter(timestamp__gte=lo, timestamp__lt=hi).delete()
        hourly_model.objects.bulk_create(rows, batch_size=1000)
from apps.magnetometer.parser import parse_dat_file


def ingest_import(import_obj):
    """Parse an already-saved MagnetometerImport's file and bulk-load its
    readings. Safe to re-run: existing timestamps are skipped, not
    duplicated, so re-parsing after a bug fix just fills in new rows."""
    import_obj.file.open("rb")
    try:
        parsed = parse_dat_file(import_obj.file)
    finally:
        import_obj.file.close()

    readings = [MagnetometerReading(source=import_obj, **row) for row in parsed.rows]
    MagnetometerReading.objects.bulk_create(readings, ignore_conflicts=True, batch_size=2000)

    import_obj.row_count = len(parsed.rows)
    import_obj.skipped_row_count = parsed.skipped
    import_obj.parsed_at = dj_timezone.now()
    span = import_obj.readings.order_by("timestamp").values_list("timestamp", flat=True)
    import_obj.first_reading_at = span.first()
    import_obj.last_reading_at = span.last()
    import_obj.save(update_fields=["row_count", "skipped_row_count", "parsed_at",
                                   "first_reading_at", "last_reading_at"])
    if import_obj.first_reading_at:
        refresh_hourly(MagnetometerReading, MagnetometerHourly,
                       import_obj.first_reading_at, import_obj.last_reading_at)
    return import_obj
