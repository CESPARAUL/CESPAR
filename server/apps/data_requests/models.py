from django.db import models

from apps.accounts.models import User
from apps.core.models import TimeStampedModel, UUIDModel
from apps.datasets.models import Dataset


class DataRequest(UUIDModel, TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        FULFILLED = "FULFILLED", "Fulfilled"

    class Category(models.TextChoices):
        # Who is asking - decides the fee band and how we reply.
        UNDERGRADUATE = "UNDERGRADUATE", "Undergraduate student"
        POSTGRADUATE = "POSTGRADUATE", "Postgraduate student (MSc/PhD)"
        ACADEMIC = "ACADEMIC", "Lecturer / academic staff"
        INSTITUTE = "INSTITUTE", "Researcher at a research institute"
        GOVERNMENT = "GOVERNMENT", "Government / public agency"
        COMMERCIAL = "COMMERCIAL", "Industry / commercial"
        OTHER = "OTHER", "Other"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="requests")
    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="requests")
    purpose = models.TextField()
    date_range_from = models.CharField(max_length=32, blank=True, null=True)
    date_range_to = models.CharField(max_length=32, blank=True, null=True)
    # When the requester ticked "I agree to the CESPAR data use terms".
    # Requests made before the terms existed have none.
    terms_accepted_at = models.DateTimeField(blank=True, null=True)
    # Blank on requests made before the field existed.
    requester_category = models.CharField(max_length=20, choices=Category.choices, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    admin_note = models.TextField(blank=True, null=True)
    archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["dataset"]),
        ]

    def __str__(self):
        return f"{self.dataset.title} request by {self.user.email}"
