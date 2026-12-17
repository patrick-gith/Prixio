# ProjectPrixio/settings.py
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# ==========================================================
# SÉCURITÉ
# ==========================================================
# ==========================================================
# DÉTECTION DU MODE
# ==========================================================

import sys

# Test mode : pytest ou manage.py test en cours d'exécution
IS_TESTING = (
    "pytest" in sys.modules
    or "test" in sys.argv
    or os.environ.get("DJANGO_TESTING") == "1"
)

# Plus de clé de secours : soit DJANGO_SECRET_KEY est définie,
# soit on lève une erreur claire (sauf en mode test).
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if IS_TESTING:
        SECRET_KEY = "test-only-key-do-not-use-in-production-xxxxxxxx"
    else:
        raise RuntimeError(
            "DJANGO_SECRET_KEY n'est pas défini. "
            "Ajoutez-le dans .env ou dans les variables Render."
        )

DEBUG = os.environ.get("DEBUG", "True").strip().lower() in ("true", "1", "yes")

if os.environ.get("RENDER"):
    if "test-only-key" in SECRET_KEY:
        raise RuntimeError(
            "Configure une vraie DJANGO_SECRET_KEY dans les variables "
            "d'environnement de Render."
        )

ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get(
        "ALLOWED_HOSTS",
        "localhost,127.0.0.1,prixio.onrender.com",
    ).split(",") if h.strip()
]

RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]
if RENDER_EXTERNAL_HOSTNAME:
    auto_origin = f"https://{RENDER_EXTERNAL_HOSTNAME}"
    if auto_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(auto_origin)

# ==========================================================
# APPLICATIONS
# ==========================================================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "corsheaders",
    "rosetta",
    "CatalogApp",
    "PricingApp",
    "CoreApp",
    "PrixioApp",
    "OmniScopeApp", 
    "django_celery_beat",
]

# Ajout conditionnel de rest_framework : évite le crash si le build
# n'a pas encore installé djangorestframework (ex. rebuild en cours).
try:
    import rest_framework  # noqa: F401
    INSTALLED_APPS.append("rest_framework")
except ImportError:
    pass

# ==========================================================
# MIDDLEWARE
# ==========================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# WhiteNoise sert les statiques uniquement en production
if not DEBUG and not IS_TESTING:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
# ==========================================================
# URLS ET TEMPLATES
# ==========================================================

ROOT_URLCONF = "ProjectPrixio.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates",
                 BASE_DIR / "ProjectPrixio" / "templates",  # ajout
                 ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "PrixioApp.context_processors.prixio_context",
            ],
        },
    },
]

WSGI_APPLICATION = "ProjectPrixio.wsgi.application"

# ==========================================================
# BASE DE DONNÉES
# ==========================================================

DATABASE_URL = os.environ.get("RENDER_DATABASE_URL") or os.environ.get("DATABASE_URL")

if DATABASE_URL:
    import dj_database_url
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL, conn_max_age=0, conn_health_checks=True,
        )
    }
elif IS_TESTING:
    # Tests : SQLite en mémoire → aucun secret requis
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }
else:
    # Dev local : variables d'env obligatoires, plus de mot de passe "1234"
    _db_password = os.environ.get("DB_PASSWORD")
    if not _db_password:
        raise RuntimeError(
            "DB_PASSWORD n'est pas défini. "
            "Soit vous utilisez DATABASE_URL/RENDER_DATABASE_URL, "
            "soit vous définissez DB_PASSWORD (voir .env.example)."
        )
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME", "Prixiodb"),
            "USER": os.environ.get("DB_USER", "guizo"),
            "PASSWORD": _db_password,
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }

# ==========================================================
# AUTHENTIFICATION
# ==========================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 6},
    },
]

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/dashboard/"
LOGOUT_REDIRECT_URL = "/"

# ==========================================================
# INTERNATIONALISATION
# ==========================================================

USE_I18N = True
USE_TZ = True

LANGUAGES = [
    ("fr", "Français"),
    ("en", "English"),
]

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Douala"

LOCALE_PATHS = [
    BASE_DIR / "locale",
]

# ==========================================================
# FICHIERS STATIQUES ET MÉDIAS
# ==========================================================

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# En DEV / tests : storage simple, pas de manifest, pas de hash.
# ==========================================================
# FICHIERS STATIQUES ET MÉDIAS
# ==========================================================

if DEBUG or IS_TESTING:
    # Dev et tests : storage simple, pas de manifest, pas de hash
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
else:
    # Production : Manifest + compression via WhiteNoise
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }
# ==========================================================
# SPÉCIFIQUE PRIXIO
# ==========================================================

BASE_CURRENCY = os.environ.get("BASE_CURRENCY", "EUR")

COMPANY_NAME = os.environ.get("COMPANY_NAME", "Prixio")
COMPANY_EMAIL = os.environ.get("COMPANY_EMAIL", "contact@prixio.app")
# ==========================================================
# SÉCURITÉ HTTPS
# ==========================================================
# ==========================================================
# SÉCURITÉ HTTPS
# ==========================================================

# On force HTTPS en production SAUF pendant les tests
# (les tests utilisent http://testserver, pas https://)
if not DEBUG and not IS_TESTING:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOW_ALL_ORIGINS = DEBUG

# Remplace EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
if DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_USE_TLS = True

DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", COMPANY_EMAIL)



# Score d'opportunité minimum pour déclencher une alerte
DEFAULT_ALERT_THRESHOLD = 75

# ==========================================================
# AUTHENTIFICATION (login / logout)
# ==========================================================

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_USERNAME = os.environ.get("TELEGRAM_BOT_USERNAME", "")
EBAY_CLIENT_ID = os.environ.get("EBAY_CLIENT_ID", "")
EBAY_CLIENT_SECRET = os.environ.get("EBAY_CLIENT_SECRET", "")
EBAY_MARKETPLACE_ID = os.environ.get("EBAY_MARKETPLACE_ID", "EBAY_FR")
# ==========================================================
# CELERY — Traitement asynchrone
# ==========================================================

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
# Compat Celery 6.0 — évite le warning de dépréciation
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Garantie at-least-once : si un worker meurt mid-task (SIGKILL), la tâche
# est redelivrée aux autres workers après `visibility_timeout` secondes.
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "visibility_timeout": 3600,   # 1h
    "fanout_prefix": True,
    "fanout_patterns": True,
}
# Format des messages
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"

# Fuseau horaire (hérite du TIME_ZONE Django)
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True

# Suivi des tâches
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_SEND_SENT_EVENT = True

# Limites de temps
CELERY_TASK_TIME_LIMIT = 30 * 60          # 30 min hard limit
CELERY_TASK_SOFT_TIME_LIMIT = 25 * 60     # 25 min soft limit (lève une exception)
CELERY_TASK_ACKS_LATE = True              # acquitte après exécution (fiabilité)
CELERY_TASK_REJECT_ON_WORKER_LOST = True  # remet en file si worker crash

# Worker
CELERY_WORKER_PREFETCH_MULTIPLIER = 1     # 1 tâche à la fois par worker
CELERY_WORKER_MAX_TASKS_PER_CHILD = 100   # recycle après 100 tâches (fuites mémoire)
CELERY_WORKER_CONCURRENCY = int(os.environ.get("CELERY_CONCURRENCY", "2"))

# Files d'attente : on sépare batch (lourd) et collect (léger)
CELERY_TASK_DEFAULT_QUEUE = "default"

# Routage EXPLICITE des tâches vers leurs queues (le décorateur `queue=`
# sur @shared_task n'est pas toujours respecté par send_task en Celery 5.4).
CELERY_TASK_ROUTES = {
    'OmniScopeApp.tasks.run_subtask':               {'queue': 'batch'},
    'OmniScopeApp.tasks.run_search':                {'queue': 'collect'},
    'OmniScopeApp.tasks.aggregate_findings':        {'queue': 'collect'},
    'OmniScopeApp.tasks.extract_entities_and_facts': {'queue': 'rag'},
    'OmniScopeApp.tasks.synthesize_findings':       {'queue': 'rag'},
    'OmniScopeApp.alerts_task.check_alerts':        {'queue': 'collect'},
    'OmniScopeApp.alerts_task.run_alert':           {'queue': 'collect'},
    'OmniScopeApp.health_tasks.retry_stuck_subtasks': {'queue': 'collect'},
}
CELERY_TASK_QUEUES = {
    "default": {"exchange": "default", "routing_key": "default"},
    "batch":   {"exchange": "batch",   "routing_key": "batch"},
    "collect": {"exchange": "collect", "routing_key": "collect"},
    "rag":     {"exchange": "rag",     "routing_key": "rag"},
}

# Retry par défaut
CELERY_TASK_ANNOTATIONS = {
    "*": {
        "max_retries": 2,
        "default_retry_delay": 60,
        "retry_backoff": True,
        "retry_backoff_max": 600,
        "retry_jitter": True,
    },
}

# Flower (dashboard)
CELERY_FLOWER_PORT = int(os.environ.get("FLOWER_PORT", "5555"))
CELERY_FLOWER_BASIC_AUTH = os.environ.get("FLOWER_BASIC_AUTH", "")  # "user:pass"
# ==========================================================
# CELERY — Worker state
# ==========================================================
# Nécessaire pour Celery 5.4+ : sinon AttributeError sur `worker_state_db`
# CELERY_WORKER_STATE_DB — laissé non défini (chaîne vide = crash Celery 5.4+)
# ==========================================================
# SALESBOT (ComeUp Sales Intelligence)
# ==========================================================
BRAVE_SEARCH_API_KEY    = os.environ.get("BRAVE_SEARCH_API_KEY", "")
SALESBOT_MIN_SCORE      = float(os.environ.get("SALESBOT_MIN_SCORE", "0.30"))
SALESBOT_MIN_CONFIDENCE = float(os.environ.get("SALESBOT_MIN_CONFIDENCE", "0.50"))

# ===== LLM (Groq / OpenAI compatibles) =====
GROQ_API_KEY  = os.environ.get("GROQ_API_KEY", "")
LLM_BASE_URL  = os.environ.get("LLM_BASE_URL", "")
LLM_MODEL     = os.environ.get("LLM_MODEL", os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))

CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"


# ═══════════════════════════════════════════════════════════════════
#  DJANGO REST FRAMEWORK
# ═══════════════════════════════════════════════════════════════════
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}


# ═══════════════════════════════════════════════════════════════════
#  CACHE (pour rate limiting)
# ═══════════════════════════════════════════════════════════════════
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "prixio",
    }
}

# ═══════════════════════════════════════════════════════════════════
#  OMNI — chiffrement des credentials DB
# ═══════════════════════════════════════════════════════════════════
OMNI_ENCRYPTION_KEY = os.environ.get("OMNI_ENCRYPTION_KEY", "") or SECRET_KEY

# ═══════════════════════════════════════════════════════════════════
#  OMNI — rate limiting (calls, window_seconds)
# ═══════════════════════════════════════════════════════════════════
OMNI_RATE_LIMIT = {
    "submit_search": (10, 60),
    "export": (20, 60),
}

# ═══════════════════════════════════════════════════════════════════
#  LOGS JSON STRUCTURÉS (optionnel)
# ═══════════════════════════════════════════════════════════════════
if os.environ.get("OMNI_JSON_LOGS", "").lower() in ("true", "1", "yes"):
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "json": {"()": "OmniScopeApp.logging_config.JsonFormatter"},
        },
        "handlers": {
            "console_json": {
                "class": "logging.StreamHandler",
                "formatter": "json",
            },
        },
        "root": {"handlers": ["console_json"], "level": "INFO"},
    }


# ═══════════════════════════════════════════════════════════════════
#  CELERY BEAT — vérification périodique des alertes OmniScope
# ═══════════════════════════════════════════════════════════════════
from celery.schedules import crontab  # noqa: E402

CELERY_BEAT_SCHEDULE = {
    "omni-check-alerts-15min": {
        "task": "OmniScopeApp.alerts_task.check_alerts",
        "schedule": crontab(minute="*/15"),
    },
}
