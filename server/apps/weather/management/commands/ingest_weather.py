from datetime import date
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from apps.weather.models import WeatherImport
from apps.weather.parser import month_from_filename
from apps.weather.services import ingest_import


class Command(BaseCommand):
    help = "Load WeatherLink YYYY-MM.wlk files (e.g. a backfill copied off the station PC)."

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+")

    def handle(self, *args, files, **options):
        for name in files:
            path = Path(name)
            ym = month_from_filename(path.name)
            if not ym:
                raise CommandError(f"{path.name}: expected YYYY-MM.wlk")
            imp, _ = WeatherImport.objects.get_or_create(month=date(ym[0], ym[1], 1))
            data = path.read_bytes()
            imp.file.save(path.name, ContentFile(data), save=False)
            imp.source_bytes = len(data)
            imp.save()
            ingest_import(imp)
            self.stdout.write(f"{path.name}: {imp.row_count} readings ({imp.skipped_row_count} skipped)")
