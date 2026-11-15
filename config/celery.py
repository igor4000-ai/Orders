"""Инстанс Celery для проекта Orders Platform."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("orders_platform")

# Ключи настроек читаются из django.conf.settings с префиксом CELERY_.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Автообнаружение tasks.py во всех приложениях INSTALLED_APPS.
app.autodiscover_tasks()
