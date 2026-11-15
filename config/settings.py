"""
Настройки проекта «Orders Platform» — backend торговой площадки.

Ключевые решения (отличие от учебного примера):
* единый settings-модуль, управляемый переменными окружения (.env);
* SQLite по умолчанию (для разработки), путь настраивается через DJANGO_DB_PATH;
* почта: SMTP, если задан EMAIL_HOST, иначе вывод в консоль;
* Celery: ключи с префиксом CELERY_* (namespace="CELERY" в config/celery.py).
"""

import sys
from datetime import timedelta
from pathlib import Path

import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Подхватываем .env из корня проекта (не коммитится, см. .env.example).
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: str = "0") -> bool:
    """Прочитать булеву переменную окружения."""
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    """Прочитать целочисленную переменную окружения."""
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# Определяем, идёт ли запуск тестов, чтобы выполнять задачи Celery синхронно.
IS_TESTING = "test" in sys.argv

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-local-key-change-me-in-production",
)

DEBUG = env_bool("DJANGO_DEBUG", "1")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Сторонние пакеты
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "drf_spectacular",
    # Приложения проекта
    "accounts",
    "catalog",
    "orders",
    "core",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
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
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# База данных: SQLite по умолчанию; путь можно переопределить (например, для Docker-тома).
_db_path = Path(os.getenv("DJANGO_DB_PATH", str(BASE_DIR / "db.sqlite3")))
if not _db_path.is_absolute():
    _db_path = BASE_DIR / _db_path

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": _db_path,
    }
}

# Собственная модель пользователя: логин по email, поле «тип» (покупатель/магазин).
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = os.getenv("DJANGO_TIME_ZONE", "Europe/Moscow")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# -------------------------------------------------------------------------
# Django REST Framework
# -------------------------------------------------------------------------
# Безопасное умолчание: все эндпоинты требуют JWT. Публичные представления
# (каталог, регистрация, логин) явно разрешают доступ через AllowAny.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Сервисный слой бросает django-ValidationError — превращаем в 400:
    "EXCEPTION_HANDLER": "core.exceptions.exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env_int("JWT_ACCESS_MINUTES", 60)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("JWT_REFRESH_DAYS", 7)),
    "AUTH_HEADER_TYPES": ("Bearer",),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Orders Platform API",
    "DESCRIPTION": "Backend торговой площадки: каталог, корзина, заказы, "
    "партнёрские прайс-листы и email-уведомления.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# -------------------------------------------------------------------------
# CORS
# -------------------------------------------------------------------------
CORS_ALLOW_ALL_ORIGINS = env_bool("CORS_ALLOW_ALL_ORIGINS", "1" if DEBUG else "0")
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

# -------------------------------------------------------------------------
# Email: SMTP, если задан EMAIL_HOST, иначе письма печатаются в консоль.
# -------------------------------------------------------------------------
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", "1")
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", "0")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "no-reply@orders-platform.local")

EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)

# -------------------------------------------------------------------------
# Celery
# -------------------------------------------------------------------------
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
# Задачи проекта — fire-and-forget (результаты никто не запрашивает),
# поэтому бэкенд результатов по умолчанию отключён. Это заодно устраняет
# до 20 секунд блокировки запроса ретраями redis-бэкенда при упавшем брокере.
# Если результаты нужны (мониторинг) — задайте URL через переменную окружения.
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "")
# В тестах и по флагу — синхронное выполнение задач (без брокера).
CELERY_TASK_ALWAYS_EAGER = env_bool(
    "CELERY_TASK_ALWAYS_EAGER", "1" if IS_TESTING else "0"
)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIME_ZONE = TIME_ZONE
CELERY_TASK_TIME_LIMIT = 10 * 60

# -------------------------------------------------------------------------
# Логирование: в консоль — достаточно для dev и docker logs.
# -------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "{asctime} {levelname:7} {name} | {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django.request": {"level": "WARNING"},
        "celery": {"level": "INFO"},
    },
}
