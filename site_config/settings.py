"""Shamba Yetu Lands: the land site, its data store, and /pay/ (M-Pesa STK push to Till 4977609).

Settings come from environment variables, or from a .env file next to manage.py (KEY=value lines).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

_env_file = BASE_DIR / ".env"
if _env_file.exists():
    for line in _env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env(key, default=""):
    return os.environ.get(key, default)


SECRET_KEY = env("SECRET_KEY", "dev-only-not-secret")
DEBUG = env("DEBUG", "True").lower() in ("1", "true", "yes")
ALLOWED_HOSTS = [h.strip() for h in env("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = ["https://" + h for h in ALLOWED_HOSTS if "." in h and h != "127.0.0.1"]
SITE_URL = env("SITE_URL", "http://127.0.0.1:8000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "pay",
    "store",
    "control",
    "members",
    "materials",
    "sacco",
    "market",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "site_config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "store.context.brand",
    ]},
}]
WSGI_APPLICATION = "site_config.wsgi.application"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
LOGIN_URL = "/control/login/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en"
TIME_ZONE = "Africa/Nairobi"
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"pay": {"handlers": ["console"], "level": "INFO"}},
}

# --- M-Pesa (Safaricom Daraja STK push) -------------------------------------------------------
# Payments go to Till 4977609. For a till, the prompt is sent with the store
# (head-office) number as SHORTCODE and the till as PARTY_B, as a "Buy Goods" payment.
# For a PayBill instead: SHORTCODE = PARTY_B = the paybill, TRANSACTION_TYPE = CustomerPayBillOnline.
MPESA_ENVIRONMENT = env("MPESA_ENVIRONMENT", "production")  # production | sandbox
MPESA_BASE_URL = env("MPESA_BASE_URL", "https://api.safaricom.co.ke" if MPESA_ENVIRONMENT == "production"
                     else "https://sandbox.safaricom.co.ke")
MPESA_CONSUMER_KEY = env("MPESA_CONSUMER_KEY")
MPESA_CONSUMER_SECRET = env("MPESA_CONSUMER_SECRET")
MPESA_SHORTCODE = env("MPESA_SHORTCODE", "4701129")       # store (head-office) number
MPESA_PASSKEY = env("MPESA_PASSKEY")
MPESA_PARTY_B = env("MPESA_PARTY_B", "4977609")           # the till customers pay
MPESA_TRANSACTION_TYPE = env("MPESA_TRANSACTION_TYPE", "CustomerBuyGoodsOnline")
MPESA_CALLBACK_URL = env("MPESA_CALLBACK_URL", f"{SITE_URL}/pay/callback/")
MPESA_CALLBACK_TOKEN = env("MPESA_CALLBACK_TOKEN")        # long random string; fake callbacks are refused

# --- The pay page -----------------------------------------------------------------------------
PAY_AMOUNTS = {int(a) for a in env("PAY_AMOUNTS", "500,1000,1500,3000").split(",") if a.strip().isdigit()}
PAY_LABEL = env("PAY_LABEL", "Shamba Yetu Lands")
PAY_PAYEE = env("PAY_PAYEE", "")  # empty: the "Pay to" name from Business details, else the business name
PAY_RETURN_URL = env("PAY_RETURN_URL", SITE_URL + "/")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env("SECURE_SSL_REDIRECT", "True").lower() in ("1", "true", "yes")
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
