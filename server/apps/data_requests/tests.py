from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.datasets.models import Dataset

ADMINS = ["aulspacelab@gmail.com", "aulspacecenter@gmail.com", "vnwankwo@aul.edu.ng"]


@override_settings(RESEND_API_KEY="", DATA_REQUEST_ADMIN_EMAILS=ADMINS,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AdminAlertTests(TestCase):
    def test_new_request_emails_admins_with_requester_as_reply_to(self):
        user = User.objects.create_user(email="student@example.com", password="x", name="Ola Student")
        dataset = Dataset.objects.create(slug="weather-data", title="Weather Station Data", category=Dataset.Category.choices[0][0],
                                         description="d", coverage="c", format="CSV")
        client = APIClient()
        client.force_authenticate(user)
        r = client.post("/api/requests", {
            "dataset_id": str(dataset.id), "purpose": "Rainfall trend analysis for my final-year project in Alimosho.",
            "requester_category": "UNDERGRADUATE", "date_range_from": "2020-01-01", "date_range_to": "2025-12-31",
            "terms_accepted": True,
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        alert = [m for m in mail.outbox if m.to == ADMINS]
        self.assertEqual(len(alert), 1)
        self.assertEqual(alert[0].reply_to, ["student@example.com"])
        self.assertIn("Weather Station Data", alert[0].subject)
        self.assertTrue(any(m.to == ["student@example.com"] for m in mail.outbox))
