"""Импорт и экспорт прайс-листов в формате YAML.

Формат прайс-листа (совпадает для загрузки и выгрузки):

    shop: Название магазина
    categories:
      101: Смартфоны
      102: Ноутбуки
    goods:
      - id: 10001              # id позиции в прайсе магазина
        category: 101
        model: Apple iPhone 15 128GB   # канонический товар площадки
        name: Смартфон Apple iPhone 15 128GB, чёрный
        price: 68990
        price_rrc: 72990
        quantity: 14
        parameters:
          Бренд: Apple
          Цвет: Чёрный
"""

import logging
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse
from urllib.request import urlopen

import yaml
from django.db import transaction

from catalog.models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
)

logger = logging.getLogger(__name__)

# Максимальный размер загружаемого прайс-листа.
MAX_PRICE_LIST_SIZE = 5 * 1024 * 1024  # 5 МБ


class PriceListError(Exception):
    """Ошибка формата/содержимого прайс-листа; текст показывается пользователю."""


def validate_price_url(url: str) -> str:
    """Проверить схему ссылки на прайс-лист (только http/https)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise PriceListError("Ссылка на прайс-лист должна начинаться с http:// или https://")
    return url


def fetch_price_list(url: str) -> str:
    """Скачать YAML-прайс по ссылке и вернуть его текст."""
    validate_price_url(url)
    try:
        with urlopen(url, timeout=15) as response:  # noqa: S310 - схема проверена
            raw = response.read(MAX_PRICE_LIST_SIZE + 1)
    except OSError as exc:
        raise PriceListError(f"Не удалось скачать прайс-лист: {exc}") from exc
    if len(raw) > MAX_PRICE_LIST_SIZE:
        raise PriceListError("Прайс-лист слишком большой (лимит 5 МБ)")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PriceListError("Прайс-лист должен быть в кодировке UTF-8") from exc


def _validate_structure(data) -> dict:
    if not isinstance(data, dict):
        raise PriceListError(
            "Прайс-лист должен быть YAML-словарём с разделами shop, categories, goods"
        )
    for key in ("shop", "categories", "goods"):
        if key not in data:
            raise PriceListError(f"В прайс-листе отсутствует раздел «{key}»")
    if not isinstance(data["categories"], dict) or not data["categories"]:
        raise PriceListError("Раздел categories должен быть непустым словарём {id: название}")
    if not isinstance(data["goods"], list):
        raise PriceListError("Раздел goods должен быть списком товаров")
    return data


def _validate_good(good) -> dict:
    if not isinstance(good, dict):
        raise PriceListError("Каждый элемент goods должен быть словарём")
    for key in ("id", "category", "model", "name", "price", "quantity"):
        if key not in good:
            raise PriceListError(f"В товаре отсутствует обязательное поле «{key}»")
    try:
        price = Decimal(str(good["price"]))
        quantity = int(good["quantity"])
    except (InvalidOperation, TypeError, ValueError):
        raise PriceListError(
            f"Поля price/quantity товара «{good.get('name', '?')}» должны быть числами"
        )
    if price <= 0:
        raise PriceListError(f"Цена товара «{good.get('name', '?')}» должна быть положительной")
    if quantity < 0:
        raise PriceListError(f"Остаток товара «{good.get('name', '?')}» не может быть отрицательным")
    return good


def import_price_list(shop: Shop, yaml_text: str) -> int:
    """Загрузить/обновить позиции магазина из YAML-текста.

    Идемпотентно: повторная загрузка обновляет существующие позиции
    (ищутся по паре «магазин + id из прайса»), а не дублирует их.
    Возвращает количество обработанных товаров.
    """
    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise PriceListError(f"Не удалось разобрать YAML: {exc}") from exc

    data = _validate_structure(data)
    declared_shop = str(data["shop"]).strip()
    if declared_shop != shop.name:
        raise PriceListError(
            f"Прайс-лист относится к магазину «{declared_shop}», а загружается в «{shop.name}»"
        )

    try:
        categories = {
            int(ext_id): str(name).strip()
            for ext_id, name in data["categories"].items()
        }
    except (TypeError, ValueError):
        raise PriceListError("Ключи в categories должны быть числовыми id")

    with transaction.atomic():
        category_map = {}
        for ext_id, category_name in categories.items():
            if not category_name:
                raise PriceListError(f"Пустое название категории (id={ext_id})")
            category, _ = Category.objects.get_or_create(name=category_name)
            shop.categories.add(category)
            category_map[ext_id] = category

        for good in data["goods"]:
            _validate_good(good)
            try:
                category = category_map[int(good["category"])]
            except (KeyError, TypeError, ValueError):
                raise PriceListError(
                    f"Товар «{good.get('name', '?')}» ссылается на неизвестную категорию "
                    f"«{good.get('category', '?')}»"
                )

            product, _ = Product.objects.get_or_create(
                name=str(good["model"]).strip(), category=category
            )

            try:
                price = Decimal(str(good["price"]))
            except InvalidOperation:
                raise PriceListError(f"Некорректная цена у товара «{good['name']}»")
            price_rrc = good.get("price_rrc")
            if price_rrc is not None:
                try:
                    price_rrc = Decimal(str(price_rrc))
                except InvalidOperation:
                    price_rrc = None

            info, _ = ProductInfo.objects.update_or_create(
                shop=shop,
                external_id=str(good["id"]),
                defaults={
                    "product": product,
                    "name": str(good["name"]).strip(),
                    "model": str(good.get("model", "")).strip(),
                    "price": price,
                    "price_rrc": price_rrc,
                    "quantity": int(good["quantity"]),
                },
            )

            # Параметры перезаписываются целиком — устаревшие исчезают.
            parameters = good.get("parameters") or {}
            if not isinstance(parameters, dict):
                raise PriceListError(
                    f"У товара «{good['name']}» parameters должен быть словарём"
                )
            ProductParameter.objects.filter(product_info=info).delete()
            parameter_rows = []
            for parameter_name, parameter_value in parameters.items():
                parameter, _ = Parameter.objects.get_or_create(
                    name=str(parameter_name).strip()
                )
                parameter_rows.append(
                    ProductParameter(
                        product_info=info,
                        parameter=parameter,
                        value=str(parameter_value),
                    )
                )
            ProductParameter.objects.bulk_create(parameter_rows)

    return len(data["goods"])


def _as_yaml_number(value: Decimal):
    """Decimal → int/float, чтобы YAML оставался читаемым."""
    return int(value) if value == value.to_integral_value() else float(value)


def export_price_list(shop: Shop) -> str:
    """Выгрузить прайс-лист магазина в тот же YAML-формат (round-trip).

    Экспортированный файл можно снова загрузить через
    POST /api/v1/partner/price-list/ или импортировать в админке.
    """
    infos = (
        shop.product_infos.select_related("product__category")
        .prefetch_related("parameters__parameter")
        .order_by("pk")
    )
    categories: dict[int, str] = {}
    goods = []
    for info in infos:
        category = info.product.category
        categories.setdefault(category.pk, category.name)
        good = {
            "id": info.external_id,
            "category": category.pk,
            "model": info.model or info.product.name,
            "name": info.name,
            "price": _as_yaml_number(info.price),
            "quantity": info.quantity,
        }
        if info.price_rrc is not None:
            good["price_rrc"] = _as_yaml_number(info.price_rrc)
        good["parameters"] = {
            item.parameter.name: item.value for item in info.parameters.all()
        }
        goods.append(good)

    payload = {"shop": shop.name, "categories": categories, "goods": goods}
    return yaml.safe_dump(
        payload, allow_unicode=True, sort_keys=False, default_flow_style=False
    )
