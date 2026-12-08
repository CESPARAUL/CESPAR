import struct
import tempfile
from datetime import datetime, timezone

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.data_requests.models import DataRequest
from apps.datasets.models import Dataset
from apps.weather.models import WeatherHourly, WeatherImport, WeatherReading
from apps.weather.parser import HEADER_FMT, REC_FMT, parse_wlk

TOKEN = "station-secret"


def record(minute, temp_f10=860, rain_clicks=0, wind10=20, gust10=40, direction=4, baro=29921):
    """One 88-byte archive record (5-minute interval, 0.01in rain gauge)."""
    values = [1, 5, 0, 0, minute, temp_f10, temp_f10 + 5, temp_f10 - 5, 850, baro, 800, 600,
              0x1000 | rain_clicks, 0, wind10, gust10, direction, direction, 100, -32768, -32768, 255, 255]
    values += [255] * 4 + [-32768] + [-32768] * 6 + [0, 0] + [255] * 6 + [255] * 6 + [255] * 4 + [255] * 7 + [255] * 7
    return struct.pack(REC_FMT, *values)


def wlk(days):
    """days: {day_of_month: [record bytes, ...]} -> a YYYY-MM.wlk file."""
    index, body, pos = [(0, 0)] * 32, b"", 0
    for day in sorted(days):
        index[day] = (len(days[day]), pos)
        body += b"".join(days[day])
        pos += len(days[day])
    header = struct.pack(HEADER_FMT, b"WDAT5.3".ljust(16, b"\0"), pos, *[v for pair in index for v in pair])
    return header + body


# 1 Nov 2026, local WAT: 00:05 and 00:10, then the record ending at local
# midnight (minute 1440) - which is 23:00 UTC on 1 Nov.
SAMPLE = wlk({1: [record(5, rain_clicks=2), record(10, temp_f10=900), record(1440, rain_clicks=1)]})


class ParserTests(TestCase):
    def test_units_and_utc(self):
        rows = parse_wlk(SAMPLE, 2026, 11).rows
        self.assertEqual(len(rows), 3)
        first = rows[0]
        self.assertEqual(first["timestamp"], datetime(2026, 10, 31, 23, 5, tzinfo=timezone.utc))  # 00:05 WAT
        self.assertAlmostEqual(first["temp_c"], 30.0, places=1)  # 86.0 F
        self.assertAlmostEqual(first["rain_mm"], 0.508)  # 2 tips x 0.254
        self.assertAlmostEqual(first["pressure_hpa"], 1013.24, places=1)
        self.assertAlmostEqual(first["wind_ms"], 0.89, places=2)  # 2 mph
        self.assertEqual(first["wind_dir_deg"], 90.0)  # code 4 = E
        self.assertIsNone(first["solar_wm2"])
        self.assertIsNone(first["uv_index"])
        self.assertEqual(rows[2]["timestamp"], datetime(2026, 11, 1, 23, 0, tzinfo=timezone.utc))

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            parse_wlk(b"x" * 300, 2026, 11)


@override_settings(STATION_UPLOAD_TOKEN=TOKEN, WEATHER_STATION_TOKEN="", MEDIA_ROOT=tempfile.mkdtemp())
class StationAndChartTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.dataset = Dataset.objects.create(slug="weather-station", title="Weather Station Records",
                                              category=Dataset.Category.WEATHER, description="d", coverage="c", format="CSV")

    def upload(self, data, name="2026-11.wlk", token=TOKEN):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return self.client.post("/api/weather/station/upload", {"file": SimpleUploadedFile(name, data)},
                                HTTP_X_STATION_TOKEN=token)

    def user(self, email, role=None):
        u = User.objects.create_user(email=email, password="x", name="A B")
        if role:
            u.role = role
            u.save()
        return u

    def test_upload_grow_and_manifest(self):
        self.assertEqual(self.upload(SAMPLE, token="wrong").status_code, 403)
        self.assertEqual(self.upload(SAMPLE, name="notes.txt").status_code, 400)
        r = self.upload(SAMPLE)
        self.assertEqual((r.status_code, r.data["readings"]), (201, 3))
        self.assertEqual(self.upload(SAMPLE).data["status"], "already_uploaded")
        grown = wlk({1: [record(5, rain_clicks=2), record(10, temp_f10=900), record(1440, rain_clicks=1)],
                     2: [record(5), record(10)]})
        r = self.upload(grown)
        self.assertEqual((r.data["status"], r.data["new_readings"]), ("loaded", 2))
        self.assertEqual(WeatherReading.objects.count(), 5)
        m = self.client.get("/api/weather/station/manifest", HTTP_X_STATION_TOKEN=TOKEN).json()
        self.assertEqual(m["months"], {"2026-11": len(grown)})
        self.assertEqual(WeatherImport.objects.get().row_count, 5)

    def test_hourly_follow_end_of_interval(self):
        self.upload(SAMPLE)
        hours = {h.timestamp: h for h in WeatherHourly.objects.all()}
        h = hours[datetime(2026, 10, 31, 23, tzinfo=timezone.utc)]
        self.assertEqual((h.readings, h.minutes), (2, 10))
        self.assertAlmostEqual(h.rain_mm, 0.508)
        self.assertAlmostEqual(h.temp_max_c, (90.5 - 32) * 5 / 9, places=2)
        # The record ending at 23:00 UTC belongs to the 22:00 hour.
        self.assertIn(datetime(2026, 11, 1, 22, tzinfo=timezone.utc), hours)

    def test_access_and_charts(self):
        self.upload(SAMPLE)
        researcher = self.user("r@x.com")
        self.client.force_authenticate(researcher)
        status = self.client.get("/api/weather/status").json()
        self.assertEqual(status["totalReadings"], 3)
        self.assertEqual([d["date"] for d in status["days"]], ["2026-11-01", "2026-10-31"])
        self.assertEqual(self.client.get("/api/weather/latest").status_code, 403)
        self.assertEqual(self.client.get("/api/weather/preview").status_code, 403)
        req = DataRequest.objects.create(user=researcher, dataset=self.dataset, purpose="p")
        self.assertEqual(self.client.get("/api/weather/preview").status_code, 200)
        req.status = DataRequest.Status.APPROVED
        req.save()
        day = self.client.get("/api/weather/latest?day=2026-10-31").json()
        self.assertEqual((day["day"], day["count"]), ("2026-10-31", 2))
        self.assertIn("tempMaxC", day["points"][0])
        daily = self.client.get("/api/weather/latest?from=2026-10-31&to=2026-11-01&resolution=day").json()
        self.assertEqual(daily["count"], 2)
        self.assertAlmostEqual(daily["points"][0]["rainMm"], 0.51, places=2)
        self.assertEqual(self.client.get("/api/weather/latest?all=1&resolution=hour").status_code, 403)
        csv = b"".join(self.client.get("/api/weather/download?from=2026-10-31&to=2026-11-01").streaming_content).decode()
        self.assertEqual(len(csv.strip().splitlines()), 4)
        self.assertTrue(csv.startswith("timestamp_utc,"))

    def test_admin_all(self):
        self.upload(SAMPLE)
        self.client.force_authenticate(self.user("a@x.com", role=User.Role.ADMIN))
        r = self.client.get("/api/weather/latest?all=1&resolution=hour").json()
        self.assertEqual(r["count"], 2)
        self.assertEqual(self.client.get("/api/weather/latest?all=1").status_code, 400)
