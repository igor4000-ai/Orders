"""Тесты оформления заказа и истории заказов покупателя."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Contact
from catalog.models import Category, Product, ProductInfo, Shop
from orders.models import Order

User = get_user_model()

BASKET_URL = "/api/v1/basket/"
ORDERS_URL = "/api/v1/orders/"


class CheckoutTests(APITestCase):
    def setUp(self):
        self.buyer = User.objects.create_user(
            email="buyer@example.com",
            password="Sup3rSecret123",
            first_name="Пётр",
            is_active=True,
        )
        self.other = User.objects.create_user(
            email="other@example.com", password="Sup3rSecret123", is_active=True
        )
        self.client.force_authenticate(self.buyer)

        self.partner = User.objects.create_user(
            email="shop@example.com",
            password="Sup3rSecret123",
            type=User.Types.SHOP,
            is_active=True,
        )
        self.shop = Shop.objects.create(name="Магазин", owner=self.partner)
        category = Category.objects.create(name="Смартфоны")

        self.iphone = ProductInfo.objects.create(
            product=Product.objects.create(name="Apple iPhone 15", category=category),
            shop=self.shop,
            external_id="101",
            name="iPhone 15, чёрный",
            model="Apple iPhone 15",
            price=Decimal("68990.00"),
            quantity=5,
        )
        self.pods = ProductInfo.objects.create(
            product=Product.objects.create(name="Apple AirPods Pro 2", category=category),
            shop=self.shop,
            external_id="102",
            name="AirPods Pro 2",
            model="Apple AirPods Pro 2",
            price=Decimal("21990.00"),
            quantity=3,
        )
        self.contact = Contact.objects.create(
            user=self.buyer, city="Москва", street="Тверская", house="1", phone="+7 900 000-00-00"
        )

    def _fill_basket(self):
        self.client.post(
            BASKET_URL,
            {
                "items": [
                    {"product_info": self.iphone.pk, "quantity": 1},
                    {"product_info": self.pods.pk, "quantity": 2},
                ]
            },
            format="json",
        )

    def test_checkout_empty_basket_rejected(self):
        response = self.client.post(ORDERS_URL, {"contact": self.contact.pk}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_checkout_with_foreign_contact_rejected(self):
        self._fill_basket()
        foreign_contact = Contact.objects.create(
            user=self.other, city="Казань", street="Баумана", house="1", phone="+7"
        )
        response = self.client.post(
            ORDERS_URL, {"contact": foreign_contact.pk}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_checkout_creates_order_and_decrements_stock(self):
        self._fill_basket()
        response = self.client.post(
            ORDERS_URL, {"contact": self.contact.pk}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], "new")
        # 68990 + 2 × 21990 = 112970
        self.assertEqual(response.data["total_sum"], "112970.00")
        self.assertEqual(len(response.data["items"]), 2)

        self.iphone.refresh_from_db()
        self.pods.refresh_from_db()
        self.assertEqual(self.iphone.quantity, 4)
        self.assertEqual(self.pods.quantity, 1)

        # Корзина после оформления пуста
        response = self.client.get(BASKET_URL)
        self.assertEqual(len(response.data["items"]), 0)

    def test_checkout_sends_confirmation_and_waybill(self):
        self._fill_basket()
        self.client.post(ORDERS_URL, {"contact": self.contact.pk}, format="json")

        # Письмо покупателю + накладная магазину
        self.assertEqual(len(mail.outbox), 2)
        recipients = [message.to[0] for message in mail.outbox]
        self.assertCountEqual(recipients, ["buyer@example.com", "shop@example.com"])

        confirmation = next(
            m for m in mail.outbox if m.to == ["buyer@example.com"]
        )
        self.assertIn("112970.00", confirmation.body)
        waybill = next(m for m in mail.outbox if m.to == ["shop@example.com"])
        self.assertIn("накладная", waybill.subject.lower())
        self.assertIn("Москва, Тверская", waybill.body)

    def test_order_history_and_detail(self):
        self._fill_basket()
        order_id = self.client.post(
            ORDERS_URL, {"contact": self.contact.pk}, format="json"
        ).data["id"]

        response = self.client.get(ORDERS_URL)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], order_id)
        self.assertEqual(response.data[0]["status_display"], "Новый")

        response = self.client.get(f"{ORDERS_URL}{order_id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["items"]), 2)

        # Чужой пользователь заказ не видит
        self.client.force_authenticate(self.other)
        response = self.client.get(f"{ORDERS_URL}{order_id}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_history_excludes_basket(self):
        self._fill_basket()  # корзина не оформлена
        response = self.client.get(ORDERS_URL)
        self.assertEqual(response.data, [])
