"""Модели заказов. Корзина — это заказ со статусом «basket»."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from accounts.models import Contact


class Order(models.Model):
    """Заказ покупателя.

    Логика статусов:
    * basket — корзина (запись создаётся при первом добавлении товара);
    * new — заказ оформлен покупателем;
    * confirmed / assembled / sent / delivered — движение по воронке;
    * canceled — отменён (товар возвращается на склад).
    """

    class Status(models.TextChoices):
        BASKET = "basket", _("Корзина")
        NEW = "new", _("Новый")
        CONFIRMED = "confirmed", _("Подтверждён")
        ASSEMBLED = "assembled", _("Собран")
        SENT = "sent", _("Отправлен")
        DELIVERED = "delivered", _("Доставлен")
        CANCELED = "canceled", _("Отменён")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="orders",
        verbose_name=_("покупатель"),
    )
    contact = models.ForeignKey(
        Contact,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
        verbose_name=_("контакт доставки"),
    )
    status = models.CharField(
        _("статус"),
        max_length=16,
        choices=Status.choices,
        default=Status.BASKET,
        db_index=True,
    )
    created_at = models.DateTimeField(_("создан"), auto_now_add=True)
    updated_at = models.DateTimeField(_("обновлён"), auto_now=True)

    class Meta:
        verbose_name = _("заказ")
        verbose_name_plural = _("заказы")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"Заказ №{self.pk} ({self.get_status_display()})"

    @property
    def total_sum(self) -> Decimal:
        return sum((item.total for item in self.items.all()), Decimal("0"))


class OrderItem(models.Model):
    """Позиция заказа/корзины: предложение магазина и количество."""

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name=_("заказ"),
    )
    product_info = models.ForeignKey(
        "catalog.ProductInfo",
        on_delete=models.PROTECT,
        related_name="order_items",
        verbose_name=_("предложение магазина"),
    )
    quantity = models.PositiveIntegerField(
        _("количество"),
        validators=(MinValueValidator(1),),
        default=1,
    )

    class Meta:
        verbose_name = _("позиция заказа")
        verbose_name_plural = _("позиции заказа")
        constraints = [
            models.UniqueConstraint(
                fields=("order", "product_info"),
                name="uniq_order_product",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_info_id} × {self.quantity}"

    @property
    def total(self) -> Decimal:
        return self.product_info.price * self.quantity
