from datetime import date, datetime, timezone

from django.db.models import Count, Max, Min, Sum
from django.db.models.functions import TruncDate
from django.http import StreamingHttpResponse
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.weather.models import WeatherHourly, WeatherImport, WeatherReading
from apps.weather.permissions import HasApprovedWeatherAccess, HasRequestedWeatherAccess
from apps.weather.services import POINT_FIELDS, daily_points, reading_point

RESOLUTIONS = ("reading", "hour", "day")
MAX_RANGE_DAYS = 90  # non-admins, per chart range or download
MAX_READING_DAYS = 31  # 5-minute detail
ROUND = {"rain_mm": 2, "wind_dir_deg": 0}


def _is_admin(user):
    from apps.accounts.models import User

    return getattr(user, "role", None) == User.Role.ADMIN


def _hourly_dicts(lo=None, hi=None):
    qs = WeatherHourly.objects.order_by("timestamp")
    if lo is not None:
        qs = qs.filter(timestamp__gte=lo)
    if hi is not None:
        qs = qs.filter(timestamp__lte=hi)
    return list(qs.values("timestamp", "minutes", "readings", *POINT_FIELDS))


def _points(resolution, lo, hi):
    if resolution == "reading":
        qs = WeatherReading.objects.order_by("timestamp")
        if lo is not None:
            qs = qs.filter(timestamp__gt=lo)
        if hi is not None:
            qs = qs.filter(timestamp__lte=hi)
        return [reading_point(r) for r in qs]
    hourly = _hourly_dicts(lo, hi)
    return hourly if resolution == "hour" else daily_points(hourly)


def _serialize(p):
    out = {"timestamp": p["timestamp"].isoformat()}
    for f in POINT_FIELDS:
        v = p.get(f)
        out[f] = None if v is None else round(v, ROUND.get(f, 1))
    return out


def station_days():
    """UTC days with readings, newest first (from the hourly table: a few
    thousand rows a year)."""
    rows = (WeatherHourly.objects.annotate(day=TruncDate("timestamp", tzinfo=timezone.utc)).values("day")
            .annotate(readings=Sum("readings"), rain=Sum("rain_mm"), hi=Max("temp_max_c"), lo=Min("temp_min_c"))
            .order_by("-day"))
    return [{"date": r["day"].isoformat(), "readings": r["readings"], "rain_mm": round(r["rain"] or 0, 1),
             "temp_max_c": r["hi"], "temp_min_c": r["lo"]} for r in rows]


def _day_bounds(day):
    lo = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    return lo, datetime.combine(day, datetime.max.time(), tzinfo=timezone.utc)


class WeatherStatusView(APIView):
    """GET /api/weather/status - freshness, coverage and the day list. Open
    to any signed-in user (no field data), like the magnetometer's."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        span = WeatherImport.objects.aggregate(first=Min("first_reading_at"), last=Max("last_reading_at"),
                                               total=Sum("row_count"))
        return Response({
            "latest_reading": span["last"].isoformat() if span["last"] else None,
            "earliest_reading": span["first"].isoformat() if span["first"] else None,
            "total_readings": span["total"] or 0,
            "days": station_days(),
        })


class WeatherLatestView(APIView):
    """GET /api/weather/latest?day=YYYY-MM-DD | from=&to= | all=1
    &resolution=reading|hour|day. Default: the newest day, every reading."""

    permission_classes = [permissions.IsAuthenticated, HasApprovedWeatherAccess]

    def get(self, request):
        q = request.query_params
        resolution = q.get("resolution", "reading")
        if resolution not in RESOLUTIONS:
            return Response({"message": "resolution must be reading, hour or day"}, status=400)
        admin = _is_admin(request.user)
        chosen = None
        if q.get("all") in ("1", "true"):
            if not admin:
                return Response({"message": "Only admins can view the whole archive at once"}, status=403)
            if resolution == "reading":
                return Response({"message": "Choose hour or day for the whole archive"}, status=400)
            lo = hi = None
        elif q.get("from") or q.get("to"):
            try:
                start, end = date.fromisoformat(q.get("from", "")), date.fromisoformat(q.get("to", ""))
            except ValueError:
                return Response({"message": "'from' and 'to' must both be YYYY-MM-DD"}, status=400)
            if end < start:
                return Response({"message": "'to' must not be before 'from'"}, status=400)
            if not admin and (end - start).days > MAX_RANGE_DAYS:
                return Response({"message": f"range must be no more than {MAX_RANGE_DAYS} days"}, status=400)
            if resolution == "reading" and (end - start).days > MAX_READING_DAYS:
                return Response({"message": f"5-minute detail is limited to {MAX_READING_DAYS} days - choose hour or day"}, status=400)
            lo, hi = _day_bounds(start)[0], _day_bounds(end)[1]
        else:
            days = station_days()
            wanted = q.get("day")
            chosen = next((d["date"] for d in days if d["date"] == wanted), None) if wanted else (days[0]["date"] if days else None)
            if wanted and not chosen:
                return Response({"message": f"No weather data for {wanted}"}, status=404)
            if chosen is None:
                return Response({"day": None, "resolution": resolution, "count": 0, "points": [], "start": None, "end": None})
            lo, hi = _day_bounds(date.fromisoformat(chosen))
        points = [_serialize(p) for p in _points(resolution, lo, hi)]
        return Response({
            "day": chosen, "all": lo is None, "resolution": resolution, "count": len(points),
            "start": points[0]["timestamp"] if points else None, "end": points[-1]["timestamp"] if points else None,
            "points": points,
        })


class WeatherPreviewView(APIView):
    """GET /api/weather/preview - the newest day, hourly, for pending requests."""

    permission_classes = [permissions.IsAuthenticated, HasRequestedWeatherAccess]

    def get(self, request):
        days = station_days()
        if not days:
            return Response({"day": None, "count": 0, "points": [], "start": None, "end": None})
        lo, hi = _day_bounds(date.fromisoformat(days[0]["date"]))
        points = [_serialize(p) for p in _points("hour", lo, hi)]
        return Response({"day": days[0]["date"], "resolution": "hour", "count": len(points),
                         "start": points[0]["timestamp"] if points else None,
                         "end": points[-1]["timestamp"] if points else None, "points": points})


CSV_COLUMNS = ("timestamp", "interval_min", "temp_c", "temp_hi_c", "temp_lo_c", "temp_in_c", "humidity", "humidity_in",
               "pressure_hpa", "rain_mm", "rain_rate_mm_h", "wind_ms", "gust_ms", "wind_dir_deg", "gust_dir_deg",
               "solar_wm2", "uv_index")


class WeatherDownloadView(APIView):
    """GET /api/weather/download?from=&to= - every 5-minute record as CSV (UTC)."""

    permission_classes = [permissions.IsAuthenticated, HasApprovedWeatherAccess]

    def get(self, request):
        try:
            start, end = date.fromisoformat(request.query_params.get("from", "")), date.fromisoformat(request.query_params.get("to", ""))
        except ValueError:
            return Response({"message": "'from' and 'to' (YYYY-MM-DD) are required"}, status=400)
        if end < start:
            return Response({"message": "'to' must not be before 'from'"}, status=400)
        if not _is_admin(request.user) and (end - start).days > MAX_RANGE_DAYS:
            return Response({"message": f"range too large - max {MAX_RANGE_DAYS} days per request"}, status=400)
        rows = (WeatherReading.objects.filter(timestamp__gt=_day_bounds(start)[0], timestamp__lte=_day_bounds(end)[1])
                .order_by("timestamp").values_list(*CSV_COLUMNS).iterator())

        def lines():
            yield "timestamp_utc,interval_min,temp_c,temp_hi_c,temp_lo_c,temp_in_c,humidity_pct,humidity_in_pct,pressure_hpa,rain_mm,rain_rate_hi_mm_h,wind_avg_ms,wind_hi_ms,wind_dir_deg,wind_hi_dir_deg,solar_wm2,uv_index\n"
            for row in rows:
                yield ",".join([row[0].isoformat()] + ["" if v is None else str(v) for v in row[1:]]) + "\n"

        response = StreamingHttpResponse(lines(), content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="cespar_weather_{start}_{end}.csv"'
        return response
