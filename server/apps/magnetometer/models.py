from django.core.validators import FileExtensionValidator
from django.db import models

from apps.core.models import TimeStampedModel, UUIDModel


class MagnetometerImport(UUIDModel, TimeStampedModel):
    """One ingested MagData_DD_Mon_YYYY.dat file — the raw daily export
    is kept here so readings can be re-parsed later if a parsing bug is
    found, without depending on the station's Google Drive folder."""

    file = models.FileField(
        upload_to="magnetometer/raw/",
        validators=[FileExtensionValidator(allowed_extensions=["dat"])],
    )
    file_date = models.DateField(unique=True)
    row_count = models.PositiveIntegerField(default=0)
    skipped_row_count = models.PositiveIntegerField(default=0)
    parsed_at = models.DateTimeField(null=True, blank=True)
    # Size of the copy last loaded. The station re-sends today's file as
    # it grows; a copy that isn't bigger than this one is a duplicate.
    source_bytes = models.PositiveBigIntegerField(default=0)
    # UTC span of the day's readings, kept here so listing the days never
    # has to scan the (millions of rows) readings table.
    first_reading_at = models.DateTimeField(null=True, blank=True)
    last_reading_at = models.DateTimeField(null=True, blank=True)
    # Days older than services.RAW_KEEP_DAYS keep one despiked mean per
    # minute instead of every ~8 s sample, so the whole archive fits the
    # free database. The raw files stay on the station Pi and its Drive copy.
    minute_averaged = models.BooleanField(default=False)

    class Meta:
        ordering = ["-file_date"]

    def __str__(self):
        return f"MagData {self.file_date} ({self.row_count} rows)"


class MagnetometerReading(models.Model):
    """Single sample from the CESPAR magnetometer, corrected on ingest:
    X/Y swapped back (the logger writes them swapped) and timestamp
    shifted +5h to UTC (the logger clock isn't corrected at the source).

    Uses a plain BigAutoField PK rather than this project's usual UUID
    convention — this table holds millions of time-series rows and is
    never addressed by individual row ID, so a UUID index would only add
    overhead with no benefit.
    """

    timestamp = models.DateTimeField(unique=True, db_index=True)
    x = models.FloatField()
    y = models.FloatField()
    z = models.FloatField()
    f = models.FloatField()
    source = models.ForeignKey(MagnetometerImport, on_delete=models.CASCADE, related_name="readings")

    class Meta:
        ordering = ["timestamp"]

    def __str__(self):
        return f"{self.timestamp.isoformat()} F={self.f:.1f}"


class MagnetometerHourly(models.Model):
    """Despiked average for one UTC hour - the same value the hour chart
    used to compute from raw readings on every request. Kept up to date on
    ingest so hour/day charts over months ("All") read a few thousand rows
    instead of millions."""

    timestamp = models.DateTimeField(unique=True)  # start of the hour, UTC
    x = models.FloatField()
    y = models.FloatField()
    z = models.FloatField()
    f = models.FloatField()
    minutes = models.PositiveSmallIntegerField()  # minutes with data; weights day averages

    class Meta:
        ordering = ["timestamp"]
