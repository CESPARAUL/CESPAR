from rest_framework.permissions import BasePermission

from apps.accounts.models import User
from apps.data_requests.models import DataRequest

WEATHER_DATASET_SLUG = "weather-station"


def _has_request(user, statuses):
    if not (user and user.is_authenticated):
        return False
    if user.role == User.Role.ADMIN:
        return True
    return DataRequest.objects.filter(user=user, dataset__slug=WEATHER_DATASET_SLUG, status__in=statuses).exists()


class HasApprovedWeatherAccess(BasePermission):
    """Admins, or an approved/fulfilled request for Weather Station Records -
    the same request workflow as the magnetometer."""

    message = "Your access request for Weather Station Records hasn't been approved yet. Submit one from the dataset page."

    def has_permission(self, request, view):
        return _has_request(request.user, [DataRequest.Status.APPROVED, DataRequest.Status.FULFILLED])


class HasRequestedWeatherAccess(BasePermission):
    """Preview: anyone with a pending or approved request, and admins."""

    message = "Request access to Weather Station Records to see a preview."

    def has_permission(self, request, view):
        return _has_request(request.user, [DataRequest.Status.PENDING, DataRequest.Status.APPROVED,
                                           DataRequest.Status.FULFILLED])
