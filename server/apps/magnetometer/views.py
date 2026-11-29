from datetime import date, datetime, timedelta, timezone

from django.db.models import Sum
from django.http import StreamingHttpResponse
from django.utils import timezone as dj_timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.magnetometer.binning import RESOLUTION_MINUTES, despike_and_bin, stream_points
from apps.magnetometer.models import MagnetometerHourly, MagnetometerImport, MagnetometerReading
from apps.magnetometer.permissions import HasApprovedMagnetometerAccess, HasRequestedMagnetometerAccess

MAX_LATEST_HOURS = 24 * 30
MAX_DOWNLOAD_DAYS = 90


ALL_DATA_MINUTE_MAX_DAYS = 31


def _is_admin(user):
    from apps.accounts.models import User

    return getattr(user, "role", None) == User.Role.ADMIN


def _chart_points(readings, resolution, lo=None, hi=None):
    """Minute charts are binned from the raw readings. Hour/day charts
    come from the stored hourly averages (see MagnetometerHourly) - reading
    millions of raw rows per request crashed or timed out the server."""
    if resolution == "minute":
        return stream_points(readings)
    hourly = MagnetometerHourly.objects.order_by("timestamp")
    if lo is not None:
        hourly = hourly.filter(timestamp__gte=lo.replace(minute=0, second=0, microsecond=0))
    if hi is not None:
        hourly = hourly.filter(timestamp__lte=hi)
    rows = list(hourly.values_list("timestamp", "x", "y", "z", "f", "minutes"))
    if resolution == "hour":
        return [{"timestamp": t, "x": x, "y": y, "z": z, "f": f} for t, x, y, z, f, _ in rows]
    days = {}
    for t, x, y, z, f, n in rows:  # minute-weighted, same as averaging the minutes
        acc = days.setdefault(t.replace(hour=0), [0.0, 0.0, 0.0, 0.0, 0])
        for i, v in enumerate((x, y, z, f)):
            acc[i] += v * n
        acc[4] += n
    return [
        {"timestamp": day, **{k: acc[i] / acc[4] for i, k in enumerate(("x", "y", "z", "f"))}}
        for day, acc in sorted(days.items())
    ]


def _station_days():
    """Each ingested daily file = one station day (24h from 05:00 UTC,
    the logger's midnight), newest first, with its UTC span."""
    # Spans are stored on each import, so this never scans the readings
    # table (millions of rows) - scanning it exceeded the 30s request limit.
    imports = (
        MagnetometerImport.objects.filter(row_count__gt=0, first_reading_at__isnull=False)
        .defer("file")
        .order_by("-file_date")
    )
    return [
        {"date": imp.file_date.isoformat(), "start": imp.first_reading_at, "end": imp.last_reading_at,
         "readings": imp.row_count, "import": imp}
        for imp in imports
    ]


class MagnetometerLatestView(APIView):
    """GET /api/magnetometer/latest?day=YYYY-MM-DD — despiked,
    1-minute-averaged readings for one station day (default: the most
    recent day on record). ?hours=N instead gives the N hours up to the
    latest reading (not up to now - the archive isn't streamed live, so
    "the last 24h from now" is usually empty). Full-resolution data is
    only available via the download endpoint."""

    permission_classes = [permissions.IsAuthenticated, HasApprovedMagnetometerAccess]

    def get(self, request):
        day = request.query_params.get("day")
        from_str, to_str = request.query_params.get("from"), request.query_params.get("to")
        resolution = request.query_params.get("resolution", "minute")
        if resolution not in RESOLUTION_MINUTES:
            return Response({"message": "resolution must be minute, hour or day"}, status=400)
        hours = None
        is_admin = _is_admin(request.user)
        all_data = request.query_params.get("all") in ("1", "true")
        if all_data:
            if not is_admin:
                return Response({"message": "Only admins can view the whole archive at once"}, status=403)
            first = MagnetometerReading.objects.order_by("timestamp").first()
            last = MagnetometerReading.objects.order_by("-timestamp").first()
            if resolution == "minute" and first and (last.timestamp - first.timestamp).days > ALL_DATA_MINUTE_MAX_DAYS:
                return Response({"message": f"The whole archive is too long for minute detail - choose hour or day, or a range of up to {ALL_DATA_MINUTE_MAX_DAYS} days"}, status=400)
            readings = MagnetometerReading.objects.all()
            chosen, lo, hi = None, None, None
        elif from_str or to_str:
            if not from_str or not to_str:
                return Response({"message": "'from' and 'to' must be used together"}, status=400)
            try:
                start, end = date.fromisoformat(from_str), date.fromisoformat(to_str)
            except ValueError:
                return Response({"message": "'from' and 'to' must be YYYY-MM-DD"}, status=400)
            if end < start:
                return Response({"message": "'to' must not be before 'from'"}, status=400)
            if not is_admin and (end - start).days > MAX_DOWNLOAD_DAYS:
                return Response({"message": f"range must be no more than {MAX_DOWNLOAD_DAYS} days"}, status=400)
            if is_admin and resolution == "minute" and (end - start).days > ALL_DATA_MINUTE_MAX_DAYS:
                return Response({"message": f"Minute detail is limited to {ALL_DATA_MINUTE_MAX_DAYS} days - choose hour or day for longer ranges"}, status=400)
            start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
            end_dt = datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc)
            readings = MagnetometerReading.objects.filter(timestamp__gte=start_dt, timestamp__lte=end_dt)
            chosen, lo, hi = None, start_dt, end_dt
        elif day or "hours" not in request.query_params:
            days = _station_days()
            chosen = next((d for d in days if d["date"] == day), None) if day else (days[0] if days else None)
            if day and not chosen:
                return Response({"message": f"No magnetometer data for {day}"}, status=404)
            readings = chosen["import"].readings.all() if chosen else MagnetometerReading.objects.none()
            lo, hi = (chosen["start"], chosen["end"]) if chosen else (None, None)
        else:
            try:
                hours = int(request.query_params.get("hours", 24))
            except ValueError:
                return Response({"message": "hours must be an integer"}, status=400)
            hours = max(1, min(hours, MAX_LATEST_HOURS))
            latest = MagnetometerReading.objects.order_by("-timestamp").first()
            until = latest.timestamp if latest else dj_timezone.now()
            readings = MagnetometerReading.objects.filter(
                timestamp__gt=until - timedelta(hours=hours), timestamp__lte=until
            )
            chosen, lo, hi = None, until - timedelta(hours=hours), until
        has_data = all_data or lo is not None
        points = _chart_points(readings, resolution, lo, hi) if has_data else []

        return Response({
            "day": chosen["date"] if chosen else None,
            "all": all_data,
            "hours": hours,
            "resolution": resolution,
            "start": points[0]["timestamp"].isoformat() if points else None,
            "end": points[-1]["timestamp"].isoformat() if points else None,
            "count": len(points),
            "points": [
                {
                    "timestamp": p["timestamp"].isoformat(),
                    "x": round(p["x"], 2),
                    "y": round(p["y"], 2),
                    "z": round(p["z"], 2),
                    "f": round(p["f"], 2),
                }
                for p in points
            ],
        })


PREVIEW_BIN_MINUTES = 10


class MagnetometerPreviewView(APIView):
    """GET /api/magnetometer/preview — what a researcher sees while their
    request is pending: the most recent station day, coarsened to
    10-minute averages. Other days, full resolution and the CSV download
    stay behind approval."""

    permission_classes = [permissions.IsAuthenticated, HasRequestedMagnetometerAccess]

    def get(self, request):
        days = _station_days()
        if not days:
            return Response({"day": None, "start": None, "end": None, "count": 0, "points": [], "bin_minutes": PREVIEW_BIN_MINUTES})
        minute_points = despike_and_bin(list(days[0]["import"].readings.order_by("timestamp")))
        bins = {}
        for p in minute_points:
            ts = p["timestamp"]
            key = ts.replace(minute=ts.minute - ts.minute % PREVIEW_BIN_MINUTES)
            bins.setdefault(key, []).append(p)
        points = [
            {"timestamp": key.isoformat(), **{f: round(sum(p[f] for p in group) / len(group), 1) for f in ("x", "y", "z", "f")}}
            for key, group in sorted(bins.items())
        ]
        return Response({
            "day": days[0]["date"],
            "start": points[0]["timestamp"],
            "end": points[-1]["timestamp"],
            "count": len(points),
            "points": points,
            "bin_minutes": PREVIEW_BIN_MINUTES,
        })


class MagnetometerStatusView(APIView):
    """GET /api/magnetometer/status — latest reading time and archive
    coverage, for a 'station is live' indicator. Deliberately left open
    to any logged-in user (not gated like /latest and /download) so
    people can see the station is active before deciding to request
    access — it reveals freshness/volume, not any actual field data."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        latest = MagnetometerReading.objects.order_by("-timestamp").first()
        earliest = MagnetometerReading.objects.order_by("timestamp").first()
        return Response({
            "latest_reading": latest.timestamp.isoformat() if latest else None,
            "earliest_reading": earliest.timestamp.isoformat() if earliest else None,
            # Summed from the imports - counting the readings table itself
            # is a full scan of millions of rows.
            "total_readings": MagnetometerImport.objects.aggregate(n=Sum("row_count"))["n"] or 0,
            # Station days on record, newest first - the chart's day picker.
            "days": [{"date": d["date"], "start": d["start"].isoformat(), "end": d["end"].isoformat(),
                      "readings": d["readings"]} for d in _station_days()],
        })


class MagnetometerDownloadView(APIView):
    """GET /api/magnetometer/download?from=YYYY-MM-DD&to=YYYY-MM-DD — raw,
    full-resolution CSV export for the requested UTC date range."""

    permission_classes = [permissions.IsAuthenticated, HasApprovedMagnetometerAccess]

    def get(self, request):
        from_str = request.query_params.get("from")
        to_str = request.query_params.get("to")
        if not from_str or not to_str:
            return Response({"message": "'from' and 'to' (YYYY-MM-DD) are required"}, status=400)
        try:
            start = date.fromisoformat(from_str)
            end = date.fromisoformat(to_str)
        except ValueError:
            return Response({"message": "'from' and 'to' must be YYYY-MM-DD"}, status=400)
        if end < start:
            return Response({"message": "'to' must not be before 'from'"}, status=400)
        if not _is_admin(request.user) and (end - start).days > MAX_DOWNLOAD_DAYS:
            return Response(
                {"message": f"range too large — max {MAX_DOWNLOAD_DAYS} days per request"},
                status=400,
            )

        start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
        end_dt = datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc)

        readings = (
            MagnetometerReading.objects.filter(timestamp__gte=start_dt, timestamp__lte=end_dt)
            .order_by("timestamp")
            .values_list("timestamp", "x", "y", "z", "f")
            .iterator()
        )

        def rows():
            yield "timestamp_utc,x_nt,y_nt,z_nt,f_nt\n"
            for timestamp, x, y, z, f in readings:
                yield f"{timestamp.isoformat()},{x},{y},{z},{f}\n"

        response = StreamingHttpResponse(rows(), content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="cespar_magnetometer_{start}_{end}.csv"'
        )
        return response
