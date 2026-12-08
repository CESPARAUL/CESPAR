from django.urls import path

from apps.weather.station import StationManifestView, StationUploadView
from apps.weather.views import WeatherDownloadView, WeatherLatestView, WeatherPreviewView, WeatherStatusView

urlpatterns = [
    path("/station/manifest", StationManifestView.as_view(), name="weather-station-manifest"),
    path("/station/upload", StationUploadView.as_view(), name="weather-station-upload"),
    path("/status", WeatherStatusView.as_view(), name="weather-status"),
    path("/latest", WeatherLatestView.as_view(), name="weather-latest"),
    path("/preview", WeatherPreviewView.as_view(), name="weather-preview"),
    path("/download", WeatherDownloadView.as_view(), name="weather-download"),
]
