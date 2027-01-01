import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent

# Minimal .env loader (no extra dependency)
_env = BASE_DIR / '.env'
if _env.exists():
    for _line in _env.read_text(encoding='utf-8').splitlines():
        _line = _line.strip()
        if _line and not _line.startswith('#') and '=' in _line:
            _k, _v = _line.split('=', 1)
            os.environ.setdefault(_k.strip(), _v.strip())

DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('true', '1', 'yes')
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = 'dev-only-change-me-in-env'
    else:
        raise RuntimeError('DJANGO_SECRET_KEY must be set when DJANGO_DEBUG=False')
# Comma-separated in production, e.g. ALLOWED_HOSTS=myapp.onrender.com
ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    'ALLOWED_HOSTS', '127.0.0.1,localhost').split(',') if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get(
    'CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()]
if not DEBUG:
    SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1', 'yes')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
X_FRAME_OPTIONS = 'SAMEORIGIN'  # allows own PDF preview iframe, blocks other sites
INSTALLED_APPS = [
    'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles',
    'core',
]
# django-storages app only when cloud blob storage is configured
if os.environ.get('USE_S3', '').lower() in ('true', '1', 'yes') or \
        os.environ.get('USE_AZURE', '').lower() in ('true', '1', 'yes'):
    INSTALLED_APPS.append('storages')
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise serves static files in production (no separate static host needed)
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'academix.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates',
              'DIRS': [], 'APP_DIRS': True,
              'OPTIONS': {'context_processors': [
                  'django.template.context_processors.request',
                  'django.contrib.auth.context_processors.auth',
                  'django.contrib.messages.context_processors.messages',
                  'core.context_processors.notifications']}}]
WSGI_APPLICATION = 'academix.wsgi.application'
# Database: SQLite only (user decision). Local = db.sqlite3 in project folder.
# Deployment: point SQLITE_PATH to a file on a PERSISTENT disk/volume,
# e.g. SQLITE_PATH=/data/db.sqlite3, and back that file up regularly.
# Honest limit: SQLite suits one app instance / one school; do not run
# multiple server instances writing to the same SQLite file.
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': os.environ.get('SQLITE_PATH') or (BASE_DIR / 'db.sqlite3'),
    'OPTIONS': {'timeout': 20},
}}
AUTH_USER_MODEL = 'core.User'
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True
STATIC_URL = 'static/'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'
                    if not DEBUG else 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
# --- Cloud blob storage for uploads (PDFs, resource files) ---
# Local demo needs NO cloud account: files stay in media/ folder.
# Production: set USE_S3=True + AWS_* vars (S3 or any S3-compatible store
# like Cloudflare R2 / DigitalOcean Spaces), OR USE_AZURE=True + AZURE_* vars.
# Files stay private: Academix download routes check permission first, and
# signed URLs (AWS_QUERYSTRING_AUTH) expire instead of being public forever.
if os.environ.get('USE_S3', '').lower() in ('true', '1', 'yes'):
    STORAGES['default'] = {'BACKEND': 'storages.backends.s3.S3Storage'}
    AWS_STORAGE_BUCKET_NAME = os.environ.get('AWS_STORAGE_BUCKET_NAME', '')
    AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID', '')
    AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY', '')
    AWS_S3_REGION_NAME = os.environ.get('AWS_S3_REGION_NAME', 'ap-south-1')
    AWS_S3_ENDPOINT_URL = os.environ.get('AWS_S3_ENDPOINT_URL') or None
    AWS_QUERYSTRING_AUTH = True          # signed, expiring URLs
    AWS_DEFAULT_ACL = None               # private bucket, no public ACL
    AWS_S3_FILE_OVERWRITE = False
elif os.environ.get('USE_AZURE', '').lower() in ('true', '1', 'yes'):
    STORAGES['default'] = {'BACKEND': 'storages.backends.azure_storage.AzureStorage'}
    AZURE_ACCOUNT_NAME = os.environ.get('AZURE_ACCOUNT_NAME', '')
    AZURE_ACCOUNT_KEY = os.environ.get('AZURE_ACCOUNT_KEY', '')
    AZURE_CONTAINER = os.environ.get('AZURE_CONTAINER', 'media')
    AZURE_URL_EXPIRATION_SECS = 3600     # signed, expiring URLs
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.6-flash')

# --- OTP delivery for forgot password (email is the main channel) ---
# Preferred/easiest: Brevo transactional email (no Gmail app password).
# Free account at brevo.com -> verify sender email -> create API key ->
# set in .env: BREVO_API_KEY=<key>, BREVO_SENDER_EMAIL=<verified sender>.
# Sender name shown to students is BREVO_SENDER_NAME (default Academix).
# SMTP is the second option: EMAIL_HOST=smtp.gmail.com, EMAIL_PORT=587,
# EMAIL_USE_TLS=True, EMAIL_HOST_USER=<school gmail>,
# EMAIL_HOST_PASSWORD=<Gmail app password>, DEFAULT_FROM_EMAIL=<same>.
# Never share/commit API keys or app passwords.
# With neither configured the forgot page honestly says email service is
# not active and the OTP is available in Manage School + server terminal.
# SMS stays dormant/optional: FAST2SMS_API_KEY, or TWILIO_ACCOUNT_SID +
# TWILIO_AUTH_TOKEN + TWILIO_FROM_NUMBER, or SMS_WEBHOOK_URL in .env.
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '')
BREVO_SENDER_EMAIL = os.environ.get('BREVO_SENDER_EMAIL', '')
BREVO_SENDER_NAME = os.environ.get('BREVO_SENDER_NAME', 'Academix')
BREVO_TIMEOUT = int(os.environ.get('BREVO_TIMEOUT', '15'))
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True').lower() in ('true', '1', 'yes')
EMAIL_TIMEOUT = int(os.environ.get('EMAIL_TIMEOUT', '15'))
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'academix@localhost')
EMAIL_BACKEND = ('django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST
                 else 'django.core.mail.backends.console.EmailBackend')
