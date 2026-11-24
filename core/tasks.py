"""Celery-задачи: отправка писем и импорт прайс-листов."""

import logging
import socket
from urllib.parse import urlparse

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)

# Сколько секунд ждать ответа брокера при быстрой TCP-проверке.
BROKER_CHECK_TIMEOUT = 0.5


def _broker_reachable() -> bool:
    """Быстрая проверка: поднят ли Redis-брокер (TCP).

    Без неё kombu при недоступном брокере ретраит подключение несколько
    секунд, блокируя HTTP-запрос. Если брокер не отвечает — задача сразу
    выполняется синхронно.
    """
    url = settings.CELERY_BROKER_URL
    if not url:
        return False
    parsed = urlparse(url)
    if parsed.scheme not in {"redis", "rediss"}:
        # Для прочих брокеров быстрой проверки нет — доверяем apply_async.
        return True
    try:
        with socket.create_connection(
            (parsed.hostname, parsed.port or 6379), timeout=BROKER_CHECK_TIMEOUT
        ):
            return True
    except OSError:
        return False


def dispatch_task(task, *args, **kwargs):
    """Отправить задачу в Celery.

    Правила выполнения:
    * при CELERY_TASK_ALWAYS_EAGER (тесты, dev без брокера) — синхронно;
    * если брокер недоступен — задача выполняется синхронно в текущем
      процессе, чтобы dev-окружение продолжало работать без Redis.
    """
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return task.apply(args=args, kwargs=kwargs)
    if not _broker_reachable():
        logger.info(
            "Брокер Celery недоступен — задача %s выполняется синхронно",
            task.name,
        )
        return task.apply(args=args, kwargs=kwargs)
    try:
        return task.apply_async(args=args, kwargs=kwargs, retry=False)
    except Exception:
        logger.warning(
            "Не удалось поставить задачу %s в очередь — выполняется синхронно",
            task.name,
        )
        return task.apply(args=args, kwargs=kwargs)


@shared_task(name="core.send_email")
def send_email_task(subject, message, recipient_list, from_email=None):
    """Асинхронная отправка письма (plain text)."""
    return send_mail(
        subject,
        message,
        from_email or settings.DEFAULT_FROM_EMAIL,
        recipient_list,
        fail_silently=False,
    )


@shared_task(name="core.import_price_list")
def import_price_list_task(shop_id, url=None, text=None):
    """Импорт прайс-листа магазина: из YAML-текста или по ссылке.

    Задача никогда не бросает исключений наружу: ошибки формата
    логируются и отправляются владельцу магазина письмом.
    """
    # Локальные импорты — чтобы избежать циклов на старте Celery.
    from catalog import services as catalog_services
    from catalog.models import Shop
    from core import emails

    shop = Shop.objects.filter(pk=shop_id).select_related("owner").first()
    if shop is None:
        logger.error("Импорт: магазин id=%s не найден", shop_id)
        return {"status": "error", "detail": "Магазин не найден"}

    try:
        if not text:
            if not url:
                raise catalog_services.PriceListError(
                    "Не передан ни файл, ни ссылка на прайс-лист"
                )
            text = catalog_services.fetch_price_list(url)
        goods_count = catalog_services.import_price_list(shop, text)
    except catalog_services.PriceListError as exc:
        logger.warning("Импорт прайса магазина «%s» не удался: %s", shop.name, exc)
        if shop.owner:
            emails.send_import_failed(shop, str(exc))
        return {"status": "error", "detail": str(exc)}
    except Exception:
        logger.exception("Импорт прайса магазина «%s»: непредвиденная ошибка", shop.name)
        if shop.owner:
            emails.send_import_failed(shop, "Внутренняя ошибка импорта")
        return {"status": "error", "detail": "Внутренняя ошибка импорта"}

    logger.info("Импорт магазина «%s»: обработано %d товаров", shop.name, goods_count)
    return {"status": "ok", "goods": goods_count}
