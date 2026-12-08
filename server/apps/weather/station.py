"""Automatic uploads from the weather station PC.

WeatherLink on the CESPAR PC keeps one archive per month
(C:\\WeatherLink\\CESPARAU\\YYYY-MM.wlk) and appends to the current one each
time it downloads from the console. The PC's scheduled task
(station/cespar_weather_uploader.ps1) asks for the manifest and sends any
month that is new or has grown; re-loading a grown month only adds the new
readings.

Auth: X-Station-Token must match WEATHER_STATION_TOKEN, or - when that isn't
set - the magnetometer's STATION_UPLOAD_TOKEN.
"""
import hmac
from datetime import date

from django.conf import settings
from django.core.files.base import ContentFile
from rest_framework import permissions, status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.weather.models import WeatherImport
from apps.weather.parser import month_from_filename
from apps.weather.services import ingest_import

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class IsWeatherStation(permissions.BasePermission):
    def has_permission(self, request, view):
        expected = getattr(settings, "WEATHER_STATION_TOKEN", "") or settings.STATION_UPLOAD_TOKEN
        given = request.headers.get("X-Station-Token", "")
        return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


class StationManifestView(APIView):
    """GET /api/weather/station/manifest -> {"months": {"2026-11": bytes}}"""

    authentication_classes = []
    permission_classes = [IsWeatherStation]

    def get(self, request):
        months = {m.strftime("%Y-%m"): size for m, size in
                  WeatherImport.objects.filter(parsed_at__isnull=False).values_list("month", "source_bytes")}
        # Keys like "2026-11" must survive the camelCase renderer untouched.
        return Response({"months": months})


class StationUploadView(APIView):
    """POST /api/weather/station/upload (multipart "file", named YYYY-MM.wlk)."""

    authentication_classes = []
    permission_classes = [IsWeatherStation]
    parser_classes = [MultiPartParser]

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            return Response({"detail": "Send the .wlk file as 'file'."}, status=status.HTTP_400_BAD_REQUEST)
        ym = month_from_filename(upload.name)
        if not ym:
            return Response({"detail": "Expected a YYYY-MM.wlk file name."}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_UPLOAD_BYTES:
            return Response({"detail": "File too large."}, status=status.HTTP_400_BAD_REQUEST)
        month = date(ym[0], ym[1], 1)
        imp, _ = WeatherImport.objects.get_or_create(month=month)
        if imp.parsed_at and upload.size <= imp.source_bytes:
            return Response({"status": "already_uploaded", "month": month.strftime("%Y-%m"), "readings": imp.row_count})
        before = imp.row_count
        old_file = imp.file.name if imp.file else None
        imp.file.save(upload.name, ContentFile(upload.read()), save=False)
        try:
            ingest_import(imp)
        except ValueError as exc:
            imp.file.storage.delete(imp.file.name)
            return Response({"detail": f"Could not read this file: {exc}"}, status=status.HTTP_400_BAD_REQUEST)
        imp.source_bytes = upload.size
        imp.save(update_fields=["file", "source_bytes"])
        if old_file and old_file != imp.file.name:
            imp.file.storage.delete(old_file)
        return Response({"status": "loaded", "month": month.strftime("%Y-%m"), "readings": imp.row_count,
                         "new_readings": imp.row_count - before, "skipped": imp.skipped_row_count},
                        status=status.HTTP_201_CREATED)
