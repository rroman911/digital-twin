"""Public HTTPS settings. The local Windows launcher still uses twin.settings."""
from hashlib import sha256
from pathlib import Path
import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


DEBUG = False

# Render's generateValue supplies a base64-encoded 256-bit value. Use a fixed
# format for the resulting Django key, without exposing the environment value.
_seed = os.environ.get("DJANGO_SECRET_KEY", "")
if len(_seed) < 32 or len(set(_seed)) < 8 or _seed.startswith("local-development"):
    raise ImproperlyConfigured("Set a high-entropy DJANGO_SECRET_KEY for the hosted service.")
SECRET_KEY = sha256(b"digital-twin/hosted/v1:" + _seed.encode()).hexdigest()

ALLOWED_HOSTS = list(dict.fromkeys(
    host.strip().lower()
    for host in (os.environ.get("RENDER_EXTERNAL_HOSTNAME", ""), *os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(","))
    if host.strip()
))
if not ALLOWED_HOSTS or any(
    host.startswith(".") or any(symbol in host for symbol in ("*", "/", ":", " ", "@"))
    for host in ALLOWED_HOSTS
):
    raise ImproperlyConfigured("Set an exact RENDER_EXTERNAL_HOSTNAME or DJANGO_ALLOWED_HOSTS (no scheme, port or wildcard).")

# Render terminates TLS before proxying to the private service. Do not bind a
# public origin directly to Gunicorn with these forwarded-header settings.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
# Policy intentionally protects only this deployed host, not other subdomains.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

_db_url = os.environ.get("DATABASE_URL", "").strip()
if _db_url:
    if not _db_url.startswith(("postgres://", "postgresql://")):
        raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL connection URL.")
    DATABASES = {"default": dj_database_url.parse(_db_url, conn_max_age=60, conn_health_checks=True, ssl_require=True)}
elif os.environ.get("DJANGO_ALLOW_EPHEMERAL_SQLITE") == "1":
    _demo_db = Path(os.environ.get("DJANGO_DEMO_DB_PATH", "/tmp/digital-twin-demo.sqlite3"))
    if not _demo_db.is_absolute() or _demo_db.resolve() == (BASE_DIR / "db.sqlite3").resolve():  # noqa: F405
        raise ImproperlyConfigured("Set an isolated absolute DJANGO_DEMO_DB_PATH, never the workspace database.")
    DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": _demo_db, "OPTIONS": {"timeout": 15}},
    }
else:
    raise ImproperlyConfigured("Set DATABASE_URL or explicitly opt in to an ephemeral SQLite demonstration.")

MIDDLEWARE = [
    MIDDLEWARE[0],  # noqa: F405
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],  # noqa: F405
]
STATIC_ROOT = BASE_DIR / "staticfiles"  # noqa: F405
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
