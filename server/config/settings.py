"""
Django settings for the CESPAR backend.
"""

from datetime import timedelta
import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

# ------------------------------------------------------------------
# Core
# ------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-dev-key-change-me")
DEBUG = env.bool("DJANGO_DEBUG", default=True)
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "0.0.0.0"]
)

# The frontend calls every API path without a trailing slash; all url
# patterns below are written to match that exactly, so disable Django's
# APPEND_SLASH redirect rather than risk a 307/308 silently dropping a
# POST/PATCH body on a mismatch.
APPEND_SLASH = False

# ------------------------------------------------------------------
# Applications
# ------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
]

LOCAL_APPS = [
    "apps.core",
    "apps.accounts",
    "apps.datasets",
    "apps.data_requests",
    "apps.bulletins",
    "apps.magnetometer",
    "apps.weather",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

AUTH_USER_MODEL = "accounts.User"

# ------------------------------------------------------------------
# Middleware
# ------------------------------------------------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ------------------------------------------------------------------
# Database — sqlite locally by default; point DATABASE_URL at Postgres
# (e.g. Aiven, matching the other MYPROJECTS backends) in production.
# ------------------------------------------------------------------
import dj_database_url

_DATABASE_URL = env("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")

DATABASES = {
    "default": dj_database_url.parse(
        _DATABASE_URL,
        conn_max_age=60,
        ssl_require=not _DATABASE_URL.startswith("sqlite"),
    )
}

# ------------------------------------------------------------------
# Password validation
# ------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ------------------------------------------------------------------
# Internationalization
# ------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Lagos"
USE_I18N = True
USE_TZ = True

# ------------------------------------------------------------------
# Static & Media
# ------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# Render terminates TLS and forwards plain HTTP; trust its header so
# build_absolute_uri() (avatar URLs, etc.) says https:// on the live site.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ------------------------------------------------------------------
# REST Framework
# ------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler",
    "DEFAULT_RENDERER_CLASSES": (
        "djangorestframework_camel_case.render.CamelCaseJSONRenderer",
    ),
    "DEFAULT_PARSER_CLASSES": (
        "djangorestframework_camel_case.parser.CamelCaseJSONParser",
    ),
}

JSON_CAMEL_CASE = {
    "UNDERSCOREIZE_KEYS": True,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        days=env.int("ACCESS_TOKEN_LIFETIME_DAYS", default=7)
    ),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# ------------------------------------------------------------------
# CORS
# ------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS", default=["http://localhost:3000"]
)
CORS_ALLOW_CREDENTIALS = True

# ------------------------------------------------------------------
# Email — Resend's HTTP API (see apps.accounts.utils.send_otp_email) is the
# primary transport when RESEND_API_KEY is set; SMTP below is the fallback
# for environments without it (e.g. local dev), and falls back further to
# printing to the console (and to the server log) when unset entirely.
# ------------------------------------------------------------------
# Shared secret the station's Raspberry Pi sends (X-Station-Token) when it
# pushes MagData_*.dat files to /api/magnetometer/station/upload. Empty =
# station uploads switched off.
STATION_UPLOAD_TOKEN = env("STATION_UPLOAD_TOKEN", default="")
# The weather station PC's token (/api/weather/station/*). Empty = it uses
# STATION_UPLOAD_TOKEN too.
WEATHER_STATION_TOKEN = env("WEATHER_STATION_TOKEN", default="")

RESEND_API_KEY = env("RESEND_API_KEY", default="")
_default_email_backend = (
    "django.core.mail.backends.smtp.EmailBackend"
    if env("EMAIL_HOST_USER", default="")
    else "django.core.mail.backends.console.EmailBackend"
)
EMAIL_BACKEND = env("EMAIL_BACKEND", default=_default_email_backend)
EMAIL_HOST = env("EMAIL_HOST", default="smtp.resend.com")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="CESPAR <no-reply@cespar.space>")

# Every new data request is emailed to these admins, with the requester as
# reply-to, so requests are handled by email (not WhatsApp).
DATA_REQUEST_ADMIN_EMAILS = env.list(
    "DATA_REQUEST_ADMIN_EMAILS",
    default=["aulspacelab@gmail.com", "aulspacecenter@gmail.com", "vnwankwo@aul.edu.ng", "oedward@aul.edu.ng"],
)

LIVE_FRONTEND_URL = "https://www.cespar.space"
_ON_SERVER = bool(os.environ.get("RENDER")) or not DEBUG
FRONTEND_BASE_URL = env("FRONTEND_BASE_URL", default=LIVE_FRONTEND_URL if _ON_SERVER else "http://localhost:3000").rstrip("/")
# Links in emails sent from the live server must never point at a
# developer's machine, even if the env var was copied from a local .env.
if _ON_SERVER and ("localhost" in FRONTEND_BASE_URL or "127.0.0.1" in FRONTEND_BASE_URL):
    FRONTEND_BASE_URL = LIVE_FRONTEND_URL

# ------------------------------------------------------------------
# Logging
# ------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
