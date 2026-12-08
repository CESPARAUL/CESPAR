from django.core.validators import FileExtensionValidator
from django.db import models

from apps.core.models import TimeStampedModel, UUIDModel


class WeatherImport(UUIDModel, TimeStampedModel):
    """One WeatherLink monthly archive (YYYY-MM.wlk) as last uploaded. The
    station PC re-sends the current month as it grows; the raw file is kept
    so readings can be re-parsed if a parsing bug is found."""

    file = models.FileField(upload_to="weather/raw/", validators=[FileExtensionValidator(allowed_extensions=["wlk"])])
    month = models.DateField(unique=True)  # first day of the month
    row_count = models.PositiveIntegerField(default=0)
    skipped_row_count = models.PositiveIntegerField(default=0)
    source_bytes = models.PositiveBigIntegerField(default=0)
    parsed_at = models.DateTimeField(null=True, blank=True)
    first_reading_at = models.DateTimeField(null=True, blank=True)
    last_reading_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-month"]

    def __str__(self):
        return f"WeatherLink {self.month:%Y-%m} ({self.row_count} readings)"


class WeatherReading(models.Model):
    """One Davis archive record (every 5 minutes at CESPAR), metric, stamped
    in UTC at the END of its interval as WeatherLink does. Plain integer PK:
    a time series never addressed by row id."""

    timestamp = models.DateTimeField(unique=True)
    interval_min = models.PositiveSmallIntegerField()
    temp_c = models.FloatField(null=True)
    temp_hi_c = models.FloatField(null=True)
    temp_lo_c = models.FloatField(null=True)
    temp_in_c = models.FloatField(null=True)
    humidity = models.FloatField(null=True)
    humidity_in = models.FloatField(null=True)
    pressure_hpa = models.FloatField(null=True)
    rain_mm = models.FloatField(default=0)
    rain_rate_mm_h = models.FloatField(null=True)
    wind_ms = models.FloatField(null=True)
    gust_ms = models.FloatField(null=True)
    wind_dir_deg = models.FloatField(null=True)
    gust_dir_deg = models.FloatField(null=True)
    solar_wm2 = models.FloatField(null=True)
    uv_index = models.FloatField(null=True)
    source = models.ForeignKey(WeatherImport, on_delete=models.CASCADE, related_name="readings")

    class Meta:
        ordering = ["timestamp"]


class WeatherHourly(models.Model):
    """Summary of one UTC hour, kept up to date on ingest so hour/day charts
    over months never read every 5-minute record."""

    timestamp = models.DateTimeField(unique=True)  # start of the hour, UTC
    readings = models.PositiveSmallIntegerField()
    minutes = models.PositiveSmallIntegerField()  # minutes covered; weights day averages
    temp_c = models.FloatField(null=True)
    temp_max_c = models.FloatField(null=True)
    temp_min_c = models.FloatField(null=True)
    humidity = models.FloatField(null=True)
    pressure_hpa = models.FloatField(null=True)
    rain_mm = models.FloatField(default=0)
    rain_rate_max_mm_h = models.FloatField(null=True)
    wind_ms = models.FloatField(null=True)
    gust_ms = models.FloatField(null=True)
    wind_dir_deg = models.FloatField(null=True)
    solar_wm2 = models.FloatField(null=True)
    uv_index = models.FloatField(null=True)

    class Meta:
        ordering = ["timestamp"]
