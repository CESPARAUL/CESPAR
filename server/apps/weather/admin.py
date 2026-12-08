from django.contrib import admin

from apps.weather.models import WeatherImport


@admin.register(WeatherImport)
class WeatherImportAdmin(admin.ModelAdmin):
    list_display = ("month", "row_count", "skipped_row_count", "source_bytes", "first_reading_at", "last_reading_at", "parsed_at")
    readonly_fields = ("row_count", "skipped_row_count", "source_bytes", "parsed_at", "first_reading_at", "last_reading_at")
