"""Тесты партнёрских операций: статус магазина, импорт/экспорт прайс-листов."""

from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase

from catalog import services
from catalog.models import ProductInfo, Shop

User = get_user_model()

STATE_URL = "/api/v1/partner/state/"
UPLOAD_URL = "/api/v1/partner/price-list/"
EXPORT_URL = "/api/v1/partner/export/"

PRICE_LIST_YAML = """
shop: Тестовый магазин
categories:
  1: Смартфоны
  2: Наушники
goods:
  - id: 101
    category: 1
    model: Apple iPhone 15
    name: Смартфон Apple iPhone 15, чёрный
    price: 68990
    price_rrc: 72990
    quantity: 5
    parameters:
      Бренд: Apple
      Цвет: Чёрный
  - id: 102
    category: 2
    model: Apple AirPods Pro 2
    name: Наушники Apple AirPods Pro 2
    price: 21990
    quantity: 3
    parameters:
      Бренд: Apple
"""


class FakeResponse:
    """Заглушка urlopen для теста загрузки прайса по ссылке."""

    def __init__(self, data: bytes):
        self._data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit=-1):
        return self._data if limit < 0 else self._data[:limit]


def yaml_upload(text: str) -> SimpleUploadedFile:
    return SimpleUploadedFile(
        "price.yaml", text.encode("utf-8"), content_type="text/yaml"
    )


class PartnerStateTests(APITestCase):
    def setUp(self):
        self.buyer = User.objects.create_user(
            email="buyer@example.com", password="Sup3rSecret123", is_active=True
        )
        self.partner = User.objects.create_user(
            email="shop@example.com",
            password="Sup3rSecret123",
            type=User.Types.SHOP,
            is_active=True,
        )
        self.shop = Shop.objects.create(name="Тестовый магазин", owner=self.partner)

    def test_state_requires_partner_role(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.get(STATE_URL)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_state_get_and_update(self):
        self.client.force_authenticate(self.partner)
        response = self.client.get(STATE_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["state"], True)

        response = self.client.put(STATE_URL, {"state": False}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.shop.refresh_from_db()
        self.assertFalse(self.shop.state)

    def test_state_requires_boolean(self):
        self.client.force_authenticate(self.partner)
        # Строка не из допустимых булевых значений
        response = self.client.put(STATE_URL, {"state": "maybe"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class PartnerPriceUploadTests(APITestCase):
    def setUp(self):
        self.partner = User.objects.create_user(
            email="shop@example.com",
            password="Sup3rSecret123",
            type=User.Types.SHOP,
            is_active=True,
        )
        self.shop = Shop.objects.create(name="Тестовый магазин", owner=self.partner)
        self.client.force_authenticate(self.partner)

    def test_upload_file_imports_goods(self):
        response = self.client.post(
            UPLOAD_URL, {"file": yaml_upload(PRICE_LIST_YAML)}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.shop.product_infos.count(), 2)

        offer = self.shop.product_infos.get(external_id="101")
        self.assertEqual(offer.quantity, 5)
        self.assertEqual(offer.price, Decimal("68990"))
        self.assertEqual(offer.parameters.count(), 2)

    def test_upload_by_url_imports_goods_and_saves_url(self):
        with patch(
            "catalog.services.urlopen",
            return_value=FakeResponse(PRICE_LIST_YAML.encode("utf-8")),
        ):
            response = self.client.post(
                UPLOAD_URL, {"url": "https://example.com/price.yaml"}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.shop.product_infos.count(), 2)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.url, "https://example.com/price.yaml")

    def test_upload_rejects_wrong_url_scheme(self):
        response = self.client.post(
            UPLOAD_URL, {"url": "ftp://example.com/price.yaml"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_upload_requires_exactly_one_source(self):
        # Оба источника сразу
        response = self.client.post(
            UPLOAD_URL,
            {"file": yaml_upload("shop: x"), "url": "https://example.com/p.yaml"},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Ни одного источника
        response = self.client.post(UPLOAD_URL, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_import_wrong_shop_name_sends_error_email(self):
        wrong_yaml = PRICE_LIST_YAML.replace("Тестовый магазин", "Другой магазин")
        response = self.client.post(
            UPLOAD_URL, {"file": yaml_upload(wrong_yaml)}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.shop.product_infos.count(), 0)
        # Владельцу отправлено письмо об ошибке импорта
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("не удалось импортировать", mail.outbox[0].body.lower())
        self.assertEqual(mail.outbox[0].to, ["shop@example.com"])

    def test_import_is_idempotent_and_updates_price(self):
        self.client.post(
            UPLOAD_URL, {"file": yaml_upload(PRICE_LIST_YAML)}, format="multipart"
        )
        updated_yaml = PRICE_LIST_YAML.replace("price: 68990", "price: 64990")
        self.client.post(
            UPLOAD_URL, {"file": yaml_upload(updated_yaml)}, format="multipart"
        )

        # Дубликатов нет, цена обновилась
        self.assertEqual(self.shop.product_infos.count(), 2)
        offer = self.shop.product_infos.get(external_id="101")
        self.assertEqual(offer.price, Decimal("64990"))

    def test_export_reimport_roundtrip(self):
        services.import_price_list(self.shop, PRICE_LIST_YAML)
        exported = services.export_price_list(self.shop)
        # Экспортированный файл корректно импортируется повторно
        count = services.import_price_list(self.shop, exported)
        self.assertEqual(count, 2)
        self.assertEqual(self.shop.product_infos.count(), 2)

    def test_export_endpoint_returns_yaml(self):
        services.import_price_list(self.shop, PRICE_LIST_YAML)
        response = self.client.get(EXPORT_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "text/yaml; charset=utf-8")
        body = response.content.decode("utf-8")
        self.assertIn("Тестовый магазин", body)
        self.assertIn("goods:", body)
