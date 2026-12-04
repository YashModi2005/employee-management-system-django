"""
Django settings for EMS_Styled.

All secrets and environment-specific values are read from environment
variables (or a local `.env` file during development). See `.env.example`.
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Load a local .env file if python-dotenv is installed (development convenience).
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:  # pragma: no cover
    pass


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# --- Core -------------------------------------------------------------------

DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is not set. Copy .env.example to .env and fill it in."
    )

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1" if DEBUG else "")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# On Vercel, also accept this deployment's own *.vercel.app addresses
# (Vercel sets these variables automatically; they have no "https://").
ON_VERCEL = bool(os.environ.get("VERCEL"))
for _var in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
    _host = os.environ.get(_var)
    if _host and _host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_host)
        CSRF_TRUSTED_ORIGINS.append(f"https://{_host}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
    "widget_tweaks",
    "employees",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Must be last: turns repeated failed logins into a lockout response.
    "axes.middleware.AxesMiddleware",
]

# WhiteNoise serves the collected CSS/JS in production (Docker / a plain server).
# Not on Vercel, whose CDN serves the files that `collectstatic` produces at build time;
# not in development either, where `runserver` serves them.
USE_WHITENOISE = env_bool("DJANGO_WHITENOISE", not DEBUG and not ON_VERCEL)
if USE_WHITENOISE:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

AUTHENTICATION_BACKENDS = [
    # Must be first: blocks authentication for locked-out users.
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

ROOT_URLCONF = "EMS_Styled.urls"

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
                "employees.context_processors.roles",
                "employees.context_processors.demo_mode",
            ],
        },
    },
]

WSGI_APPLICATION = "EMS_Styled.wsgi.application"

# SQLite by default (fine for development). In production set DATABASE_URL,
# e.g. postgres://USER:PASSWORD@HOST:5432/DBNAME
if os.environ.get("DATABASE_URL"):
    import dj_database_url

    DATABASES = {
        "default": dj_database_url.config(
            # Serverless (Vercel) should not hold connections open between requests: set 0 there.
            conn_max_age=int(os.environ.get("DJANGO_CONN_MAX_AGE", "0" if ON_VERCEL else "600")),
            conn_health_checks=True,
        ),
    }
    # Connection poolers in "transaction" mode (Neon's pooled URL, PgBouncer) don't
    # support server-side cursors; Django's docs say to turn them off.
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = env_bool("DJANGO_DB_POOLED", ON_VERCEL)
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# --- Authentication ---------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Where @login_required-style checks send anonymous users.
LOGIN_URL = "role_select"

# Branded "this page was out of date" page instead of Django's plain CSRF error.
CSRF_FAILURE_VIEW = "employees.views.csrf_failure"

# Brute-force protection (django-axes): lock a username+IP pair after
# 5 failed logins for 1 hour.
AXES_FAILURE_LIMIT = int(os.environ.get("AXES_FAILURE_LIMIT", "5"))
AXES_COOLOFF_TIME = 1  # hours
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True

# --- Security headers / cookies --------------------------------------------

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# These default to "on" whenever DEBUG is off, and can be overridden per environment.
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
# Load balancers often check health over plain HTTP.
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
# Start small; raise to 31536000 (1 year) once HTTPS is confirmed working.
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "0"))
# Set to True only when running behind a proxy (Nginx, Render, etc.) that sets X-Forwarded-Proto.
if env_bool("DJANGO_BEHIND_PROXY", ON_VERCEL):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # Lock out attackers by their real IP (set by the proxy), not the proxy's own IP.
    AXES_CLIENT_IP_CALLABLE = "employees.net.client_ip"

# --- I18N / static ----------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # In production, files get compressed and fingerprinted by `collectstatic`
    # so browsers can cache them safely. Development uses plain files.
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if USE_WHITENOISE
        else "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Email (password reset, error reports) ----------------------------------

# Without EMAIL_HOST, emails are printed to the console instead of being sent.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "EMS <no-reply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# Password-reset links stay valid for 1 hour.
PASSWORD_RESET_TIMEOUT = 60 * 60

# People who get an email with the details whenever the site hits an error.
# Format: "Name <email>,Other <email>"
ADMINS = [
    (addr.split("<")[0].strip() or addr, addr.split("<")[-1].rstrip(">").strip())
    for addr in env_list("DJANGO_ADMINS")
]

# --- Leave ------------------------------------------------------------------

# Days that do not count toward leave (Monday=0 ... Sunday=6). Default: Saturday and Sunday.
# For a 6-day week set LEAVE_WEEKEND_DAYS=6 in .env.
LEAVE_WEEKEND_DAYS = [int(d) for d in env_list("LEAVE_WEEKEND_DAYS", "5,6")]

# --- Public demo ------------------------------------------------------------

# Shows shared demo logins on the sign-in pages and allows `manage.py seed_demo`,
# which DELETES all non-superuser data. Only for a throwaway demo deployment.
DEMO_MODE = env_bool("DJANGO_DEMO_MODE", False)
# Vercel Cron sends "Authorization: Bearer <CRON_SECRET>" to the daily reset URL.
CRON_SECRET = os.environ.get("CRON_SECRET", "")

# --- Backups ----------------------------------------------------------------

BACKUP_DIR = Path(os.environ.get("BACKUP_DIR", BASE_DIR / "backups"))
BACKUP_KEEP = int(os.environ.get("BACKUP_KEEP", "14"))

# --- Logging ----------------------------------------------------------------

# Everything goes to the console (shows up in `docker compose logs` or your
# hosting provider's log viewer). Server errors are also emailed to ADMINS.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
        "mail_admins": {
            "class": "django.utils.log.AdminEmailHandler",
            "level": "ERROR",
            "filters": ["require_debug_false"],
        },
    },
    "filters": {
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    "loggers": {
        "django.request": {"handlers": ["console", "mail_admins"], "level": "ERROR", "propagate": False},
        "axes": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
