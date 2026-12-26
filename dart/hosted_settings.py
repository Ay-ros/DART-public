"""Render Free with PostgreSQL and private, path-style S3 storage (Neon or R2)."""
import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


# Render's filesystem cannot persist uploads or a local database.
for key in (
    "SECRET_KEY", "DATABASE_URL", "RENDER_EXTERNAL_HOSTNAME",
    "AWS_S3_ENDPOINT_URL", "AWS_S3_REGION_NAME", "AWS_STORAGE_BUCKET_NAME",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
):
    if not os.environ.get(key, "").strip():
        raise ImproperlyConfigured(f"Missing hosted setting: {key}")

if DEBUG or not IS_RENDER:
    raise ImproperlyConfigured("Use DEBUG=False on Render.")
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("Use the Neon PostgreSQL connection URL.")
if DATABASES["default"].get("OPTIONS", {}).get("sslmode") not in (
    "require", "verify-ca", "verify-full",
):
    raise ImproperlyConfigured("Use a PostgreSQL URL with sslmode=require or stronger.")

ALLOWED_HOSTS = [os.environ["RENDER_EXTERNAL_HOSTNAME"].strip()]
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]

# Never log password-reset URLs to the console when SMTP is absent.
if not EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"

endpoint = urlsplit(AWS_S3_ENDPOINT_URL)
if endpoint.scheme != "https" or not endpoint.hostname or endpoint.path not in ("", "/"):
    raise ImproperlyConfigured("Use an HTTPS S3 endpoint without the bucket name.")

# Both providers use private bucket policy instead of per-object ACLs.
# PrivateMediaStorage injects ACL in _save, so use the standard backend here.
AWS_S3_ADDRESSING_STYLE = "path"
AWS_DEFAULT_ACL = None
AWS_S3_OBJECT_PARAMETERS = {
    "CacheControl": "private, no-store",
    "ContentDisposition": "inline",
}
DEFAULT_FILE_STORAGE = "storages.backends.s3.S3Storage"
STORAGES = {
    "default": {"BACKEND": DEFAULT_FILE_STORAGE},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
