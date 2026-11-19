"""Email-уведомления.

Все письма уходят через Celery-задачу (см. core.tasks.dispatch_task),
поэтому отправка не блокирует HTTP-запрос.
"""

from decimal import Decimal

from core.tasks import dispatch_task, send_email_task

SITE_NAME = "Orders Platform"


def _send(subject: str, message: str, recipients) -> None:
    dispatch_task(send_email_task, subject, message, list(recipients))


def send_registration_confirmation(user, token: str) -> None:
    """Письмо с одноразовым токеном подтверждения email."""
    message = (
        f"Здравствуйте!\n\n"
        f"Вы зарегистрировались на платформе «{SITE_NAME}».\n\n"
        f"Для подтверждения email отправьте запрос:\n"
        f"POST /api/v1/auth/confirm/\n"
        f'Тело запроса: {{"email": "{user.email}", "token": "{token}"}}\n\n'
        f"Токен подтверждения: {token}\n\n"
        f"Если вы не регистрировались — просто удалите это письмо."
    )
    _send(f"{SITE_NAME}: подтверждение регистрации", message, [user.email])


def send_password_reset(user, new_password: str) -> None:
    """Письмо с новым паролем (запрошен сброс)."""
    message = (
        f"Здравствуйте!\n\n"
        f"Ваш новый пароль для входа на «{SITE_NAME}»:\n\n"
        f"{new_password}\n\n"
        f"Рекомендуем хранить его в надёжном месте."
    )
    _send(f"{SITE_NAME}: восстановление пароля", message, [user.email])


def _render_items(items) -> str:
    lines = []
    for item in items:
        info = item.product_info
        lines.append(
            f"  • {info.name} — {item.quantity} шт. × {info.price} руб. = {item.total} руб."
        )
    return "\n".join(lines)


def send_order_confirmation(order) -> None:
    """Подтверждение заказа покупателю."""
    items = list(order.items.select_related("product_info__shop"))
    message = (
        f"Здравствуйте, {order.user.get_full_name()}!\n\n"
        f"Вы оформили заказ №{order.pk} на «{SITE_NAME}».\n\n"
        f"{_render_items(items)}\n\n"
        f"Итого: {order.total_sum} руб.\n"
        f"Доставка: {order.contact.address}, тел. {order.contact.phone}.\n\n"
        f"Статус заказа: {order.get_status_display()}.\n"
        f"История заказов: GET /api/v1/orders/."
    )
    _send(f"{SITE_NAME}: заказ №{order.pk} принят", message, [order.user.email])


def send_order_waybill(order, shop) -> None:
    """Накладная магазину: только его позиции + адрес доставки."""
    if shop.owner is None:
        return
    items = [
        item
        for item in order.items.select_related("product_info")
        if item.product_info.shop_id == shop.pk
    ]
    shop_total = sum((item.total for item in items), Decimal("0"))
    message = (
        f"Здравствуйте!\n\n"
        f"Новый заказ №{order.pk} на «{SITE_NAME}» содержит ваши товары:\n\n"
        f"{_render_items(items)}\n\n"
        f"Сумма по вашим позициям: {shop_total} руб.\n\n"
        f"Доставка: {order.contact.address}, тел. {order.contact.phone}\n"
        f"Покупатель: {order.user.get_full_name()} ({order.user.email}).\n\n"
        f"Заказы магазина: GET /api/v1/partner/orders/."
    )
    _send(
        f"{SITE_NAME}: накладная к заказу №{order.pk}",
        message,
        [shop.owner.email],
    )


def send_order_status_changed(order, old_status: str) -> None:
    """Уведомление покупателя о смене статуса заказа."""
    old_title = order.Status(old_status).label if old_status in order.Status.values else old_status
    message = (
        f"Здравствуйте, {order.user.get_full_name()}!\n\n"
        f"Статус вашего заказа №{order.pk} изменён:\n"
        f"«{old_title}» → «{order.get_status_display()}».\n\n"
        f"История заказов: GET /api/v1/orders/."
    )
    _send(
        f"{SITE_NAME}: заказ №{order.pk} — {order.get_status_display()}",
        message,
        [order.user.email],
    )


def send_import_failed(shop, reason: str) -> None:
    """Уведомление магазину о неудачном импорте прайс-листа."""
    if shop.owner is None:
        return
    message = (
        f"Здравствуйте!\n\n"
        f"Не удалось импортировать прайс-лист магазина «{shop.name}»:\n\n"
        f"{reason}\n\n"
        f"Проверьте файл и загрузите его повторно: POST /api/v1/partner/price-list/."
    )
    _send(f"{SITE_NAME}: ошибка импорта прайс-листа", message, [shop.owner.email])
