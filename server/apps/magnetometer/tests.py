import tempfile
from datetime import date

from django.core import mail
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.data_requests.models import DataRequest
from apps.datasets.models import Dataset
from apps.magnetometer.models import MagnetometerImport, MagnetometerReading
from apps.magnetometer.services import ingest_import

# Three real lines in the station's MagData_*.dat format (logger time,
# X/Y swapped) - 00:00 logger time is 05:00 UTC.
DAT = (
    "2026 3 3 0 0 7 54924.32358 16658.80762 16571.52914 59739.99532 -50.00000\n"
    "2026 3 3 0 0 15 55051.05672 16800.60526 16727.67393 59939.11310 -50.00000\n"
    "2026 3 3 0 1 23 55087.88106 16836.23401 16774.30215 59995.93033 -50.00000\n"
    "not a reading\n"
)


from unittest.mock import patch

from apps.magnetometer import services as mag_services

_RAW_KEEP = mag_services.RAW_KEEP_DAYS


def setUpModule():
    # Most tests use a March 2026 sample day and check raw-sample
    # behaviour, so keep every day raw unless a test says otherwise.
    mag_services.RAW_KEEP_DAYS = 100_000


def tearDownModule():
    mag_services.RAW_KEEP_DAYS = _RAW_KEEP


@override_settings(RESEND_API_KEY="", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   FRONTEND_BASE_URL="https://cespar.space", MEDIA_ROOT=tempfile.mkdtemp())
class MagnetometerRequestFlowTests(TestCase):
    """Request -> pending (no data) -> admin approves -> requester gets the
    charts, the day list and the CSV, and an email pointing at them."""

    def setUp(self):
        self.dataset = Dataset.objects.create(
            slug="magnetometer-data", title="Magnetometer Data", category=Dataset.Category.MAGNETOMETER,
            description="Field data", coverage="AUL station", format="CSV")
        self.researcher = User.objects.create_user(email="ada@example.com", password="x", name="Ada")
        self.admin = User.objects.create_user(email="lead@example.com", password="x", name="Lead", role=User.Role.ADMIN)
        imp = MagnetometerImport(file_date=date(2026, 3, 3))
        imp.file.save("MagData_03_Mar_2026.dat", ContentFile(DAT.encode()), save=True)
        ingest_import(imp)
        self.client = APIClient()

    def as_user(self, user):
        self.client.force_authenticate(user)
        return self.client

    def test_parse_applies_the_station_corrections(self):
        first = MagnetometerReading.objects.order_by("timestamp").first()
        self.assertEqual(first.timestamp.isoformat(), "2026-03-03T05:00:07+00:00")  # +5h to UTC
        self.assertAlmostEqual(first.x, 16658.80762)  # X/Y swapped back
        self.assertAlmostEqual(first.y, 54924.32358)
        self.assertEqual(MagnetometerImport.objects.get().skipped_row_count, 1)

    def test_request_approve_view_download(self):
        client = self.as_user(self.researcher)
        body = {"datasetId": str(self.dataset.id), "purpose": "Studying storm onsets over Lagos."}
        # A period and the terms are both required.
        self.assertEqual(client.post("/api/requests", body, format="json").status_code, 400)
        body.update(dateRangeFrom="2026-03-01", dateRangeTo="2026-03-31")
        res = client.post("/api/requests", {**body, "requesterCategory": "POSTGRADUATE"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("terms", res.data["message"])
        self.assertEqual(client.post("/api/requests", {**body, "termsAccepted": True, "dateRangeTo": "2026-02-01"},
                                     format="json").status_code, 400)  # ends before it starts
        res = client.post("/api/requests", {**body, "termsAccepted": True}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("category", res.data["message"])
        res = client.post("/api/requests", {**body, "termsAccepted": True, "requesterCategory": "POSTGRADUATE"},
                          format="json")
        self.assertEqual(res.status_code, 201, res.data)
        saved = DataRequest.objects.get()
        self.assertEqual((saved.date_range_from, saved.date_range_to), ("2026-03-01", "2026-03-31"))
        self.assertIsNotNone(saved.terms_accepted_at)
        self.assertEqual(saved.requester_category, "POSTGRADUATE")
        request_id = res.data["request"]["id"]

        # Pending: the day list and a coarse preview are visible; full data isn't.
        preview = client.get("/api/magnetometer/preview").data
        self.assertEqual(preview["day"], "2026-03-03")
        self.assertEqual(preview["count"], 1)  # both minutes fall in one 10-minute bin
        status = client.get("/api/magnetometer/status").data
        self.assertEqual([d["date"] for d in status["days"]], ["2026-03-03"])
        self.assertEqual(client.get("/api/magnetometer/latest").status_code, 403)
        self.assertEqual(client.get("/api/magnetometer/download?from=2026-03-03&to=2026-03-03").status_code, 403)

        # Researchers can't approve themselves.
        self.assertEqual(client.patch(f"/api/requests/{request_id}", {"status": "APPROVED"}, format="json").status_code, 403)

        mail.outbox.clear()
        res = self.as_user(self.admin).patch(f"/api/requests/{request_id}", {"status": "APPROVED"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn("view the charts", res.data["request"]["admin_note"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://cespar.space/magnetometer", mail.outbox[0].alternatives[0][0])

        client = self.as_user(self.researcher)
        chart = client.get("/api/magnetometer/latest").data  # defaults to the latest station day
        self.assertEqual(chart["day"], "2026-03-03")
        self.assertEqual(chart["count"], 2)  # 2 one-minute bins
        csv = b"".join(client.get("/api/magnetometer/download?from=2026-03-03&to=2026-03-03").streaming_content).decode()
        self.assertEqual(csv.splitlines()[0], "timestamp_utc,x_nt,y_nt,z_nt,f_nt")
        self.assertEqual(len(csv.splitlines()), 4)
        self.assertEqual(client.get("/api/magnetometer/latest?day=2020-01-01").status_code, 404)

    def test_no_preview_without_a_request(self):
        self.assertEqual(self.as_user(self.researcher).get("/api/magnetometer/preview").status_code, 403)

    def test_hours_window_ends_at_the_latest_reading_not_now(self):
        data = self.as_user(self.admin).get("/api/magnetometer/latest?hours=24").data
        self.assertEqual(data["count"], 2)

    def test_approved_user_can_preview_a_range_at_each_resolution(self):
        client = self.as_user(self.admin)
        minute = client.get("/api/magnetometer/latest?from=2026-03-03&to=2026-03-03&resolution=minute")
        hour = client.get("/api/magnetometer/latest?from=2026-03-03&to=2026-03-03&resolution=hour")
        day = client.get("/api/magnetometer/latest?from=2026-03-03&to=2026-03-03&resolution=day")
        self.assertEqual(minute.status_code, 200)
        self.assertEqual(minute.data["count"], 2)
        self.assertEqual(hour.data["count"], 1)
        self.assertEqual(day.data["count"], 1)
        self.assertEqual(day.data["resolution"], "day")

    def test_approving_on_the_django_admin_change_page_emails_the_requester(self):
        req = DataRequest.objects.create(user=self.researcher, dataset=self.dataset, purpose="Storm study for my thesis.")
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        from django.test import Client
        web = Client()
        web.force_login(self.admin)
        mail.outbox.clear()
        url = f"/admin/data_requests/datarequest/{req.pk}/change/"
        page = web.get(url)
        self.assertEqual(page.status_code, 200)
        form = page.context["adminform"].form
        data = {k: (v.pk if hasattr(v, "pk") else v) for k, v in form.initial.items() if v is not None}
        data.update({"status": "APPROVED", "purpose": req.purpose, "user": str(req.user_id), "dataset": str(req.dataset_id)})
        res = web.post(url, data)
        self.assertEqual(res.status_code, 302, res.content[:600])
        req.refresh_from_db()
        self.assertEqual(req.status, "APPROVED")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ada@example.com"])
        web.post(url, {**data, "admin_note": req.admin_note})  # saving again doesn't re-send
        self.assertEqual(len(mail.outbox), 1)

    def test_admin_upload_reads_the_date_and_loads_readings(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import Client
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        web = Client()
        web.force_login(self.admin)
        body = DAT.replace("2026 3 3", "2025 3 1").encode()
        res = web.post("/admin/magnetometer/magnetometerimport/add/",
                       {"file": SimpleUploadedFile("MagData_01_Mar_2025.dat", body), "file_date": ""})
        self.assertEqual(res.status_code, 302)
        imp = MagnetometerImport.objects.get(file_date=date(2025, 3, 1))
        self.assertEqual(imp.row_count, 3)
        res = web.post("/admin/magnetometer/magnetometerimport/add/",
                       {"file": SimpleUploadedFile("MagData_01_Mar_2025.dat", body), "file_date": ""})
        self.assertEqual(res.status_code, 200)  # same day twice is refused


@override_settings(STATION_UPLOAD_TOKEN="pi-secret", MEDIA_ROOT=tempfile.mkdtemp())
class StationUploadTests(TestCase):
    """The station Pi pushes its daily files; growing files top up, and
    the same copy twice changes nothing."""

    URL = "/api/magnetometer/station/upload"

    def send(self, body, name="MagData_03_Mar_2026.dat", token="pi-secret"):
        from django.core.files.uploadedfile import SimpleUploadedFile
        client = APIClient()
        headers = {"HTTP_X_STATION_TOKEN": token} if token else {}
        return client.post(self.URL, {"file": SimpleUploadedFile(name, body.encode())}, format="multipart", **headers)

    def test_wrong_or_missing_token_is_refused(self):
        self.assertEqual(self.send(DAT, token="nope").status_code, 403)
        self.assertEqual(self.send(DAT, token=None).status_code, 403)
        self.assertFalse(MagnetometerImport.objects.exists())

    @override_settings(STATION_UPLOAD_TOKEN="")
    def test_switched_off_without_a_token_configured(self):
        self.assertEqual(self.send(DAT, token="").status_code, 403)

    def test_partial_day_then_grown_file_then_duplicate(self):
        lines = DAT.splitlines(keepends=True)
        first = "".join(lines[:2])
        res = self.send(first)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["new_readings"], 2)
        res = self.send(DAT)  # the logger kept writing
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["new_readings"], 1)
        self.assertEqual(MagnetometerReading.objects.count(), 3)
        res = self.send(DAT)  # same copy again
        self.assertEqual(res.data["status"], "already_uploaded")
        self.assertEqual(MagnetometerReading.objects.count(), 3)

    def test_manifest_lists_days_and_sizes(self):
        self.send(DAT)
        res = APIClient().get("/api/magnetometer/station/manifest", HTTP_X_STATION_TOKEN="pi-secret")
        self.assertEqual(res.data["days"], {"2026-03-03": len(DAT.encode())})

    def test_bad_file_name_is_refused(self):
        self.assertEqual(self.send(DAT, name="notes.dat").status_code, 400)


DAT_LATER = (
    "2026 6 1 0 0 7 54924.0 16658.0 16571.0 59739.0 -50.0\n"
    "2026 6 1 0 2 7 54925.0 16659.0 16572.0 59740.0 -50.0\n"
)


@override_settings(RESEND_API_KEY="", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   FRONTEND_BASE_URL="https://cespar.space", MEDIA_ROOT=tempfile.mkdtemp())
class AdminAllDataTests(TestCase):
    """Admins can see the whole archive ("All") and any range; everyone
    still lands on the newest station day by default."""

    as_user = MagnetometerRequestFlowTests.as_user

    def setUp(self):
        MagnetometerRequestFlowTests.setUp(self)
        imp = MagnetometerImport(file_date=date(2026, 6, 1))
        imp.file.save("MagData_01_Jun_2026.dat", ContentFile(DAT_LATER.encode()), save=True)
        ingest_import(imp)
        self.researcher_with_access = User.objects.create_user(email="ok@example.com", password="x", name="Ok")
        DataRequest.objects.create(user=self.researcher_with_access, dataset=self.dataset,
                                   purpose="Long enough purpose text.", status=DataRequest.Status.APPROVED)

    def test_default_is_the_newest_station_day(self):
        data = self.as_user(self.admin).get("/api/magnetometer/latest").data
        self.assertEqual(data["day"], "2026-06-01")
        self.assertEqual(data["count"], 2)

    def test_admin_all_covers_every_day(self):
        data = self.as_user(self.admin).get("/api/magnetometer/latest?all=1&resolution=hour").data
        self.assertTrue(data["all"])
        self.assertEqual(data["start"][:10], "2026-03-03")
        self.assertEqual(data["end"][:10], "2026-06-01")
        self.assertEqual(data["count"], 2)  # one hour bucket on each day

    def test_all_at_minute_detail_over_a_month_is_refused_clearly(self):
        res = self.as_user(self.admin).get("/api/magnetometer/latest?all=1&resolution=minute")
        self.assertEqual(res.status_code, 400)
        self.assertIn("hour or day", res.data["message"])

    def test_only_admins_get_all(self):
        res = self.as_user(self.researcher_with_access).get("/api/magnetometer/latest?all=1&resolution=hour")
        self.assertEqual(res.status_code, 403)

    def test_long_ranges_are_admin_only(self):
        url = "/api/magnetometer/latest?from=2026-03-01&to=2026-06-30&resolution=day"
        self.assertEqual(self.as_user(self.researcher_with_access).get(url).status_code, 400)
        res = self.as_user(self.admin).get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 2)
        dl = "/api/magnetometer/download?from=2026-03-01&to=2026-06-30"
        self.assertEqual(self.as_user(self.researcher_with_access).get(dl).status_code, 400)
        csv = b"".join(self.as_user(self.admin).get(dl).streaming_content).decode()
        self.assertEqual(len(csv.splitlines()), 1 + 3 + 2)

    def test_hourly_averages_are_kept_on_ingest(self):
        from apps.magnetometer.models import MagnetometerHourly
        hours = list(MagnetometerHourly.objects.values_list("timestamp", "minutes"))
        self.assertEqual([(t.isoformat(), n) for t, n in hours],
                         [("2026-03-03T05:00:00+00:00", 2), ("2026-06-01T05:00:00+00:00", 2)])
        day = self.as_user(self.admin).get("/api/magnetometer/latest?all=1&resolution=day").data
        self.assertEqual([p["timestamp"][:10] for p in day["points"]], ["2026-03-03", "2026-06-01"])
        minute = self.as_user(self.admin).get("/api/magnetometer/latest?day=2026-06-01").data["points"]
        self.assertAlmostEqual(day["points"][1]["f"], round(sum(p["f"] for p in minute) / 2, 2), places=1)


@override_settings(STATION_UPLOAD_TOKEN="pi-secret", MEDIA_ROOT=tempfile.mkdtemp())
class HourlyTopUpTests(TestCase):
    URL = StationUploadTests.URL

    def test_a_growing_file_updates_its_hour(self):
        from apps.magnetometer.models import MagnetometerHourly
        lines = DAT.splitlines(keepends=True)
        StationUploadTests.send(self, "".join(lines[:1]))
        self.assertEqual(MagnetometerHourly.objects.get().minutes, 1)
        StationUploadTests.send(self, DAT)
        self.assertEqual(MagnetometerHourly.objects.get().minutes, 2)


class SpikeRemovalTests(TestCase):
    """remove_spikes: isolated jumps go, real steps and gaps are left alone."""

    def series(self, values, start_minute=0):
        from datetime import datetime, timedelta, timezone
        t0 = datetime(2026, 3, 3, 5, tzinfo=timezone.utc)
        return [{"timestamp": t0 + timedelta(minutes=start_minute + i), "x": v, "y": v, "z": v, "f": v}
                for i, v in enumerate(values)]

    def test_spike_is_replaced_by_the_level_around_it(self):
        from apps.magnetometer.binning import remove_spikes
        values = [100.0 + 0.3 * (i % 3) for i in range(30)]
        values[10] = 900.0  # one-minute spike
        values[20:23] = [40.0, 35.0, 42.0]  # three-minute dip
        out = [p["x"] for p in remove_spikes(self.series(values))]
        self.assertAlmostEqual(out[10], 100.3, delta=1)
        self.assertTrue(all(abs(v - 100.3) < 1 for v in out[20:23]), out[20:23])

    def test_a_real_step_is_kept(self):
        from apps.magnetometer.binning import remove_spikes
        values = [100.0] * 15 + [160.0] * 15  # storm sudden commencement
        self.assertEqual([p["x"] for p in remove_spikes(self.series(values))], values)

    def test_small_wiggles_are_kept(self):
        from apps.magnetometer.binning import remove_spikes
        values = [100.0, 100.2, 100.1, 100.3, 100.1, 105.0, 100.2, 100.1, 100.3, 100.2, 100.1]
        self.assertEqual([p["x"] for p in remove_spikes(self.series(values))], values)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class MinuteAveragedHistoryTests(TestCase):
    """Days older than RAW_KEEP_DAYS keep one mean per minute."""

    def make(self, text, day=date(2026, 3, 3)):
        imp = MagnetometerImport(file_date=day)
        imp.file.save("MagData_03_Mar_2026.dat", ContentFile(text.encode()), save=True)
        return imp

    def test_old_day_is_stored_as_minute_means(self):
        with patch.object(mag_services, "RAW_KEEP_DAYS", 60):
            imp = ingest_import(self.make(DAT), today=date(2026, 12, 8))
        imp.refresh_from_db()
        self.assertTrue(imp.minute_averaged)
        stamps = list(imp.readings.order_by("timestamp").values_list("timestamp", flat=True))
        self.assertEqual([t.second for t in stamps], [0, 0])  # 2 minutes, not 3 samples
        self.assertEqual(imp.row_count, 2)

    def test_raw_days_are_thinned_once_they_age(self):
        imp = ingest_import(self.make(DAT), today=date(2026, 3, 4))
        self.assertEqual(imp.readings.count(), 3)
        with patch.object(mag_services, "RAW_KEEP_DAYS", 60):
            self.assertEqual(mag_services.thin_old_days(today=date(2026, 12, 8)), 1)
            self.assertEqual(mag_services.thin_old_days(today=date(2026, 12, 8)), 0)
        imp.refresh_from_db()
        self.assertTrue(imp.minute_averaged)
        self.assertEqual(imp.readings.count(), 2)
        self.assertFalse(imp.file)
