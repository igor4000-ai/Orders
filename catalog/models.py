"""Модели каталога: магазины, категории, товары и предложения с параметрами."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Shop(models.Model):
    """Магазин-партнёр площадки."""

    name = models.CharField(_("название"), max_length=64, unique=True)
    url = models.URLField(_("ссылка на прайс-лист"), blank=True)
    state = models.BooleanField(_("принимает заказы"), default=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shops",
        verbose_name=_("аккаунт магазина"),
    )

    class Meta:
        verbose_name = _("магазин")
        verbose_name_plural = _("магазины")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class Category(models.Model):
    """Категория товаров, общая для всей площадки.

    Связь с магазинами отражает, какие категории встречались
    в прайс-листах магазина (используется при импорте).
    """

    name = models.CharField(_("название"), max_length=128, unique=True)
    shops = models.ManyToManyField(
        Shop,
        blank=True,
        related_name="categories",
        verbose_name=_("магазины"),
    )

    class Meta:
        verbose_name = _("категория")
        verbose_name_plural = _("категории")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    """Товар площадки: каноническое наименование (поле model из прайса).

    Один и тот же товар могут предлагать разные магазины —
    их предложения лежат в ProductInfo.
    """

    name = models.CharField(_("наименование"), max_length=255)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name=_("категория"),
    )

    class Meta:
        verbose_name = _("товар")
        verbose_name_plural = _("товары")
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("name", "category"),
                name="uniq_product_name_per_category",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class ProductInfo(models.Model):
    """Предложение товара конкретным магазином (позиция прайс-листа)."""

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="infos",
        verbose_name=_("товар"),
    )
    shop = models.ForeignKey(
        Shop,
        on_delete=models.CASCADE,
        related_name="product_infos",
        verbose_name=_("магазин"),
    )
    external_id = models.CharField(_("id в прайс-листе"), max_length=64)
    name = models.CharField(_("наименование в прайсе"), max_length=255)
    model = models.CharField(_("модель/артикул"), max_length=255, blank=True)
    price = models.DecimalField(_("цена, руб."), max_digits=10, decimal_places=2)
    price_rrc = models.DecimalField(
        _("рекомендованная розничная цена, руб."),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    quantity = models.PositiveIntegerField(_("остаток на складе"), default=0)

    class Meta:
        verbose_name = _("предложение магазина")
        verbose_name_plural = _("предложения магазинов")
        ordering = ("product__name", "price")
        constraints = [
            models.UniqueConstraint(
                fields=("shop", "external_id"),
                name="uniq_shop_external_id",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.shop}: {self.name}"


class Parameter(models.Model):
    """Название параметра товара (Бренд, Память и т.п.)."""

    name = models.CharField(_("название"), max_length=128, unique=True)

    class Meta:
        verbose_name = _("параметр")
        verbose_name_plural = _("параметры")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class ProductParameter(models.Model):
    """Значение параметра для конкретного предложения магазина."""

    product_info = models.ForeignKey(
        ProductInfo,
        on_delete=models.CASCADE,
        related_name="parameters",
        verbose_name=_("предложение"),
    )
    parameter = models.ForeignKey(
        Parameter,
        on_delete=models.CASCADE,
        related_name="values",
        verbose_name=_("параметр"),
    )
    value = models.CharField(_("значение"), max_length=255)

    class Meta:
        verbose_name = _("значение параметра")
        verbose_name_plural = _("значения параметров")
        constraints = [
            models.UniqueConstraint(
                fields=("product_info", "parameter"),
                name="uniq_parameter_per_offer",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.parameter}={self.value}"
