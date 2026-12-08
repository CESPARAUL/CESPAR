from django.utils import timezone as dj_timezone

from datetime import date, timedelta

from django.db import transaction

from apps.magnetometer.binning import aggregate_points, despike_and_bin, stream_points
from apps.magnetometer.models import MagnetometerHourly, MagnetometerImport, MagnetometerReading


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


# Full ~8 s detail is kept for this many recent days; older days are kept
# as one despiked mean per minute (see MagnetometerImport.minute_averaged).
RAW_KEEP_DAYS = 60


class _Row:
    __slots__ = ("timestamp", "x", "y", "z", "f")

    def __init__(self, timestamp, x, y, z, f):
        self.timestamp, self.x, self.y, self.z, self.f = timestamp, x, y, z, f


def minute_means(rows):
    """Raw samples -> one within-minute-despiked mean per minute, stamped at
    the start of the minute. The cross-minute spike pass still runs when
    charts are drawn, exactly as for raw days."""
    return despike_and_bin(rows)


def is_old(file_date, today=None):
    return file_date < (today or date.today()) - timedelta(days=RAW_KEEP_DAYS)


def _finish(import_obj, stored, skipped=None):
    import_obj.row_count = stored
    if skipped is not None:
        import_obj.skipped_row_count = skipped
    import_obj.parsed_at = dj_timezone.now()
    span = import_obj.readings.order_by("timestamp").values_list("timestamp", flat=True)
    import_obj.first_reading_at = span.first()
    import_obj.last_reading_at = span.last()
    import_obj.save(update_fields=["row_count", "skipped_row_count", "parsed_at", "first_reading_at",
                                   "last_reading_at", "minute_averaged"])
    if import_obj.first_reading_at:
        refresh_hourly(MagnetometerReading, MagnetometerHourly,
                       import_obj.first_reading_at, import_obj.last_reading_at)


def ingest_import(import_obj, today=None):
    """Parse an already-saved MagnetometerImport's file and bulk-load its
    readings. Safe to re-run: existing timestamps are skipped, not
    duplicated, so re-parsing after a bug fix just fills in new rows. Days
    older than RAW_KEEP_DAYS are stored as minute means."""
    import_obj.file.open("rb")
    try:
        parsed = parse_dat_file(import_obj.file)
    finally:
        import_obj.file.close()

    if is_old(import_obj.file_date, today):
        import_obj.minute_averaged = True
        rows = minute_means([_Row(**r) for r in parsed.rows])
        rows = [{k: r[k] for k in ("timestamp", "x", "y", "z", "f")} for r in rows]
    else:
        rows = parsed.rows
    readings = [MagnetometerReading(source=import_obj, **row) for row in rows]
    MagnetometerReading.objects.bulk_create(readings, ignore_conflicts=True, batch_size=2000)
    _finish(import_obj, import_obj.readings.count(), parsed.skipped)
    return import_obj


def thin_old_days(limit=3, today=None):
    """Turn up to `limit` raw days that have aged past RAW_KEEP_DAYS into
    minute means (run after each station upload, so the database stays
    small without a scheduler). Returns how many days were thinned."""
    cutoff = (today or date.today()) - timedelta(days=RAW_KEEP_DAYS)
    done = 0
    for imp in MagnetometerImport.objects.filter(minute_averaged=False, file_date__lt=cutoff,
                                                 row_count__gt=0).order_by("file_date")[:limit]:
        raw = imp.readings.order_by("timestamp")
        means = minute_means([_Row(*v) for v in raw.values_list("timestamp", "x", "y", "z", "f")])
        with transaction.atomic():
            raw.delete()
            MagnetometerReading.objects.bulk_create(
                [MagnetometerReading(source=imp, **{k: m[k] for k in ("timestamp", "x", "y", "z", "f")}) for m in means],
                ignore_conflicts=True, batch_size=2000)
            imp.minute_averaged = True
            _finish(imp, imp.readings.count())
        if imp.file:
            imp.file.delete(save=False)
            MagnetometerImport.objects.filter(pk=imp.pk).update(file="")
        done += 1
    return done
