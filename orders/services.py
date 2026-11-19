"""Бизнес-логика корзины и заказов.

Инварианты:
* количество в корзине не превышает остаток на складе магазина;
* при оформлении заказа остаток списывается атомарно (F-выражения);
* при отмене заказа остаток возвращается на склад.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from accounts.models import Contact
from catalog.models import ProductInfo
from core import emails
from orders.models import Order, OrderItem

# Статусы, доступные для назначения магазином/админом.
CHANGEABLE_STATUSES = (
    Order.Status.CONFIRMED,
    Order.Status.ASSEMBLED,
    Order.Status.SENT,
    Order.Status.DELIVERED,
    Order.Status.CANCELED,
)
TERMINAL_STATUSES = (Order.Status.DELIVERED, Order.Status.CANCELED)


def get_basket(user) -> Order:
    """Вернуть корзину пользователя (создаётся при первом обращении)."""
    basket, _ = Order.objects.get_or_create(user=user, status=Order.Status.BASKET)
    return basket


def _check_stock(product_info: ProductInfo, requested: int) -> None:
    if requested > product_info.quantity:
        raise ValidationError(
            f"«{product_info.name}»: в наличии только {product_info.quantity} шт."
        )


def add_to_basket(user, items) -> Order:
    """Добавить позиции в корзину (количество суммируется)."""
    basket = get_basket(user)
    with transaction.atomic():
        for item in items:
            info = item["product_info"]
            existing = basket.items.filter(product_info=info).first()
            new_quantity = (existing.quantity if existing else 0) + item["quantity"]
            _check_stock(info, new_quantity)
            if existing is not None:
                existing.quantity = new_quantity
                existing.save(update_fields=["quantity"])
            else:
                OrderItem.objects.create(
                    order=basket, product_info=info, quantity=item["quantity"]
                )
    return basket


def update_basket_items(user, items) -> Order:
    """Изменить количество по id позиций корзины."""
    basket = get_basket(user)
    with transaction.atomic():
        for entry in items:
            order_item = basket.items.select_related("product_info").filter(
                pk=entry["id"]
            ).first()
            if order_item is None:
                raise ValidationError(
                    f"Позиция {entry['id']} не найдена в вашей корзине"
                )
            _check_stock(order_item.product_info, entry["quantity"])
            order_item.quantity = entry["quantity"]
            order_item.save(update_fields=["quantity"])
    return basket


def remove_from_basket(user, item_ids) -> int:
    """Удалить указанные позиции из корзины, вернуть число удалённых."""
    basket = get_basket(user)
    deleted, _ = basket.items.filter(pk__in=item_ids).delete()
    if not deleted:
        raise ValidationError("В корзине не найдено ни одной из указанных позиций")
    return deleted


def clear_basket(user) -> int:
    """Полностью очистить корзину."""
    basket = get_basket(user)
    deleted, _ = basket.items.all().delete()
    return deleted


def place_order(user, contact: Contact) -> Order:
    """Оформить заказ из корзины.

    Списывает товар со складов, переводит корзину в статус «новый»
    и отправляет письма: подтверждение покупателю и накладные магазинам.
    """
    basket = get_basket(user)
    if not basket.items.exists():
        raise ValidationError("Корзина пуста — добавьте товары перед оформлением заказа")
    if contact.user_id != user.pk:
        raise ValidationError("Указан чужой контакт доставки")

    with transaction.atomic():
        for item in basket.items.select_related("product_info"):
            _check_stock(item.product_info, item.quantity)
            # Атомарное списание: защита от ухода остатка в минус.
            updated = ProductInfo.objects.filter(
                pk=item.product_info_id, quantity__gte=item.quantity
            ).update(quantity=F("quantity") - item.quantity)
            if not updated:
                raise ValidationError(
                    f"«{item.product_info.name}»: товар только что закончился"
                )
        basket.status = Order.Status.NEW
        basket.contact = contact
        basket.save(update_fields=["status", "contact", "updated_at"])

    order = Order.objects.prefetch_related(
        "items__product_info__shop"
    ).get(pk=basket.pk)
    emails.send_order_confirmation(order)
    for shop in {item.product_info.shop for item in order.items.all()}:
        emails.send_order_waybill(order, shop)
    return order


def change_status(order: Order, new_status: str, *, current_status: str | None = None) -> Order:
    """Сменить статус заказа и уведомить покупателя.

    Правила: корзину менять нельзя; терминальные статусы (доставлен,
    отменён) окончательны; назначать «корзина» и «новый» нельзя;
    при отмене товар возвращается на склад.
    """
    current = current_status or order.status

    if current == Order.Status.BASKET:
        raise ValidationError("Корзину нельзя перевести в другой статус — сначала оформите заказ")
    if current in TERMINAL_STATUSES:
        raise ValidationError(f"Заказ уже в терминальном статусе «{order.Status(current).label}»")
    if new_status not in CHANGEABLE_STATUSES:
        raise ValidationError("Недопустимый статус заказа")
    if new_status == current:
        raise ValidationError(f"Заказ уже в статусе «{order.Status(current).label}»")

    old_status = current
    with transaction.atomic():
        if new_status == Order.Status.CANCELED:
            for item in order.items.select_related("product_info"):
                ProductInfo.objects.filter(pk=item.product_info_id).update(
                    quantity=F("quantity") + item.quantity
                )
        order.status = new_status
        order.save(update_fields=["status", "updated_at"])

    emails.send_order_status_changed(order, old_status)
    return order
