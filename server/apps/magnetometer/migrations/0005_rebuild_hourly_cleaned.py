from django.db import migrations


def rebuild(apps, schema_editor):
    """Recompute every stored hourly average with the new spike removal
    (binning.remove_spikes), one day at a time, so hour/day charts match
    the cleaned minute charts."""
    from apps.magnetometer.services import refresh_hourly

    Import = apps.get_model("magnetometer", "MagnetometerImport")
    Reading = apps.get_model("magnetometer", "MagnetometerReading")
    Hourly = apps.get_model("magnetometer", "MagnetometerHourly")
    days = Import.objects.filter(first_reading_at__isnull=False).order_by("file_date")
    for start, end in days.values_list("first_reading_at", "last_reading_at"):
        refresh_hourly(Reading, Hourly, start, end)


class Migration(migrations.Migration):

    dependencies = [
        ("magnetometer", "0004_hourly_averages"),
    ]

    operations = [
        migrations.RunPython(rebuild, migrations.RunPython.noop),
    ]
