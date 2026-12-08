"""Settings. Override via environment variables for production."""
import os
from email.utils import formataddr, parseaddr
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(path):
    """Read KEY=VALUE lines from backend/.env (written by the CONFIGURE .bat files)."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').replace("\\n", "\n"))


_load_env(BASE_DIR / ".env")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")   # SET THIS IN PRODUCTION
DEBUG = os.getenv("DEBUG", "1") == "1"
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "erp",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages"]},
}]
WSGI_APPLICATION = "config.wsgi.application"

# SQLite by default. For PostgreSQL set DB_NAME, DB_USER, DB_PASSWORD, DB_HOST.
if os.getenv("DB_NAME"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql", "NAME": os.getenv("DB_NAME"),
        "USER": os.getenv("DB_USER"), "PASSWORD": os.getenv("DB_PASSWORD"),
        "HOST": os.getenv("DB_HOST", "localhost"), "PORT": os.getenv("DB_PORT", "5432")}}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

AUTH_USER_MODEL = "erp.User"
LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
}
SIMPLE_JWT = {"ACCESS_TOKEN_LIFETIME": timedelta(hours=12)}


# Business settings
COMPANY_PREFIX = os.getenv("COMPANY_PREFIX", "AUR")   # numbers look like AUR/QT/2026-27/0001
DEFAULT_GST = 18

# ---- Company details printed on every PDF ----
# The registered legal display name is fixed; contact, address and tax details remain configurable.
# Fixed legal display name: legacy environment values must not appear on documents.
COMPANY_NAME = "Aura Software Pvt Ltd"
COMPANY_ADDRESS = os.getenv("COMPANY_ADDRESS", "Your address line 1\nCity, State - PIN")
COMPANY_GSTIN = os.getenv("COMPANY_GSTIN", "27XXXXXXXXXXXXX")
COMPANY_STATE = os.getenv("COMPANY_STATE", "Maharashtra")   # decides CGST+SGST vs IGST
COMPANY_EMAIL = os.getenv("COMPANY_EMAIL", "sales@example.com")
COMPANY_PHONE = os.getenv("COMPANY_PHONE", "+91 00000 00000")
COMPANY_BANK = os.getenv("COMPANY_BANK", "Bank: XXXX|A/c Name: Aura Software|A/c No: 0000|IFSC: XXXX0000")  # '|' = new line

# ---- Email (set EMAIL_HOST etc. for real sending; otherwise emails print in the terminal) ----
if os.getenv("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.getenv("EMAIL_HOST"); EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", ""); EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_SSL = EMAIL_PORT == 465   # port 465 = SSL, 587 = STARTTLS
    EMAIL_USE_TLS = not EMAIL_USE_SSL
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
# Preserve the configured SMTP mailbox, but standardise the sender display name.
_sender_config = os.getenv("DEFAULT_FROM_EMAIL", COMPANY_EMAIL).strip()
_sender_address = parseaddr(_sender_config)[1] or _sender_config
DEFAULT_FROM_EMAIL = formataddr((COMPANY_NAME, _sender_address)) if _sender_address else COMPANY_NAME

# Standard document wording. Have final wording reviewed by the company's CA/legal adviser.
QUOTATION_STANDARD_TERMS = """1. Quotation validity: This proposal is valid for the period/date stated in the quotation. Prices and availability may be revised after expiry.
2. Taxes: Prices are exclusive of GST and other statutory levies unless expressly stated. Applicable taxes will be charged at the rates in force on the date of supply/invoice.
3. Payment: Payment shall be made as per the payment terms stated in this quotation. Unless otherwise agreed in writing, order processing and license activation will commence after receipt of the agreed payment and required customer details.
4. Order acceptance: Orders are subject to written acceptance by Aura Software Pvt Ltd and confirmation of product/license availability by the respective OEM or distributor.
5. License and subscription: Software licenses, subscriptions, renewals and usage rights are governed by the applicable OEM/end-user license agreement and product policies.
6. Cancellation and refund: Once a software license, subscription or service has been provisioned/activated or an order has been placed with the OEM/distributor, cancellation, change or refund is subject to the OEM/distributor policy and applicable law.
7. Customer information: The customer is responsible for the accuracy of its legal name, billing address, GSTIN, purchase order and license activation email ID. Changes after order processing may not be possible or may involve additional charges/delay.
8. Scope: This quotation covers only the products, quantities and services specifically listed. Any additional products, services, customization, training or work will be quoted separately.
9. Support and warranty: Product warranty, updates and technical support, where applicable, will be provided in accordance with the relevant OEM policy and the scope stated in this quotation.
10. Force majeure: Delays caused by events beyond reasonable control, including OEM/distributor delays, outages or government restrictions, will not constitute a breach to the extent permitted by applicable law.
11. Acceptance: A customer purchase order or written acceptance referencing this quotation/revision will constitute acceptance of the stated scope, prices and terms, subject to applicable law."""

TAX_INVOICE_STANDARD_TERMS = """1. Payment is due on or before the due date mentioned on this invoice, unless otherwise agreed in writing.
2. Please quote the invoice number in all payment correspondence and remittance advice.
3. Any discrepancy in the invoice should be brought to our attention promptly so that it can be reviewed and corrected in accordance with applicable law.
4. Software license and subscription usage is governed by the applicable OEM/end-user license agreement.
5. This invoice is subject to applicable Indian laws and GST provisions."""

TAX_INVOICE_TDS_DECLARATION = """TDS DECLARATION: Tax Deducted at Source (TDS), wherever applicable, should be deducted and deposited strictly in accordance with the applicable provisions of the Income-tax Act, 1961 and rules thereunder. Please use the correct PAN of the deductee and provide the TDS certificate (Form 16A or other prescribed certificate, as applicable) within the statutory timelines. Where the applicable law permits exclusion of separately indicated GST from the TDS base, the deduction should be computed accordingly. Any short deduction, non-deposit or delay in furnishing the certificate arising from the deductor's non-compliance will remain the deductor's responsibility."""


# ---- WhatsApp Cloud API (Meta). Leave blank => app gives a click-to-chat link instead ----
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_ID = os.getenv("WHATSAPP_PHONE_ID", "")
COMPANY_LOGO = os.getenv("COMPANY_LOGO", "")   # optional: full path to a PNG/JPG logo shown on purchase orders


# ---- ORC (commission) rules. All values can be overridden in backend/.env ----
# TDS applies to an ORC when its gross amount is ABOVE the threshold (rupees).
ORC_TDS_PERCENT = os.getenv("ORC_TDS_PERCENT", "10")                 # e.g. 10 => 10% TDS
ORC_TDS_THRESHOLD = os.getenv("ORC_TDS_THRESHOLD", "20000")          # TDS only when gross > this
# PER_ORC      : threshold is tested on each ORC separately (default).
# FY_AGGREGATE : threshold is tested on the recipient's total approved ORCs in the financial year.
ORC_TDS_BASIS = os.getenv("ORC_TDS_BASIS", "PER_ORC")
# 0 => TDS on the WHOLE gross amount once above threshold; 1 => TDS only on the part above the threshold.
ORC_TDS_ON_EXCESS_ONLY = os.getenv("ORC_TDS_ON_EXCESS_ONLY", "0") == "1"
