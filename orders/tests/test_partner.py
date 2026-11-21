"""Тесты партнёрских заказов: список, фильтр по статусу, смена статуса."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Contact
from catalog.models import Category, Product, ProductInfo, Shop
from orders import services
from orders.models import Order

User = get_user_model()

BASKET_URL = "/api/v1/basket/"
PARTNER_ORDERS_URL = "/api/v1/partner/orders/"


class PartnerOrdersBase(APITestCase):
    def setUp(self):
        self.buyer = User.objects.create_user(
            email="buyer@example.com",
            password="Sup3rSecret123",
            first_name="Пётр",
            is_active=True,
        )

        self.partner1 = User.objects.create_user(
            email="shop1@example.com", password="Sup3rSecret123",
            type=User.Types.SHOP, is_active=True,
        )
        self.partner2 = User.objects.create_user(
            email="shop2@example.com", password="Sup3rSecret123",
            type=User.Types.SHOP, is_active=True,
        )
        self.shop1 = Shop.objects.create(name="Магазин 1", owner=self.partner1)
        self.shop2 = Shop.objects.create(name="Магазин 2", owner=self.partner2)

        category = Category.objects.create(name="Смартфоны")
        product = Product.objects.create(name="Apple iPhone 15", category=category)
        self.offer1 = ProductInfo.objects.create(
            product=product, shop=self.shop1, external_id="1",
            name="iPhone 15 (магазин 1)", model="Apple iPhone 15",
            price=Decimal("68990.00"), quantity=10,
        )
        # Тот же товар у второго магазина
        self.offer2 = ProductInfo.objects.create(
            product=product, shop=self.shop2, external_id="1",
            name="iPhone 15 (магазин 2)", model="Apple iPhone 15",
            price=Decimal("67990.00"), quantity=10,
        )
        # Товар только у первого магазина
        self.offer1_only = ProductInfo.objects.create(
            product=Product.objects.create(name="Pixel 8", category=category),
            shop=self.shop1, external_id="2",
            name="Pixel 8 (магазин 1)", model="Google Pixel 8",
            price=Decimal("59990.00"), quantity=10,
        )

        self.contact = Contact.objects.create(
            user=self.buyer, city="Москва", street="Тверская", house="1", phone="+7 900 000-00-00"
        )

    def _place_order(self):
        """Оформить заказ из корзины: 2×shop1 + 1×shop2."""
        self.client.force_authenticate(self.buyer)
        self.client.post(
            BASKET_URL,
            {
                "items": [
                    {"product_info": self.offer1.pk, "quantity": 2},
                    {"product_info": self.offer1_only.pk, "quantity": 1},
                    {"product_info": self.offer2.pk, "quantity": 1},
                ]
            },
            format="json",
        )
        response = self.client.post(
            "/api/v1/orders/", {"contact": self.contact.pk}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.data["id"]


class PartnerOrderListTests(PartnerOrdersBase):
    def test_partner_orders_require_partner_role(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.get(PARTNER_ORDERS_URL)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_partner_sees_only_own_items_and_buyer_info(self):
        order_id = self._place_order()
        self.client.force_authenticate(self.partner1)

        response = self.client.get(PARTNER_ORDERS_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        order = response.data[0]
        self.assertEqual(order["id"], order_id)
        # Только свои позиции (shop1), без позиций конкурента
        self.assertEqual(len(order["items"]), 2)
        self.assertTrue(
            all(item["product_info"]["shop"]["name"] == "Магазин 1" for item in order["items"])
        )
        # Сумма только по своим позициям: 2 × 68990 + 59990 = 197970
        self.assertEqual(order["total_sum"], "197970.00")
        # Данные для доставки
        self.assertEqual(order["buyer"]["email"], "buyer@example.com")
        self.assertEqual(order["contact"]["city"], "Москва")

    def test_partner_orders_exclude_basket(self):
        # Неоформленная корзина с товаром партнёра
        self.client.force_authenticate(self.buyer)
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer1.pk, "quantity": 1}]},
            format="json",
        )
        self.client.force_authenticate(self.partner1)
        response = self.client.get(PARTNER_ORDERS_URL)
        self.assertEqual(response.data, [])

    def test_partner_orders_filter_by_status(self):
        self._place_order()
        self.client.force_authenticate(self.partner1)
        # Пока заказ «новый» — фильтр по confirmed пуст
        response = self.client.get(PARTNER_ORDERS_URL, {"status": "confirmed"})
        self.assertEqual(response.data, [])
        response = self.client.get(PARTNER_ORDERS_URL, {"status": "new"})
        self.assertEqual(len(response.data), 1)

    def test_partner_cannot_change_foreign_order(self):
        self._place_order()
        # Заказ без позиций shop2 не виден партнёру 2? Он есть (offer2 внутри),
        # поэтому создадим заказ только из товаров shop1
        self.client.force_authenticate(self.buyer)
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer1_only.pk, "quantity": 1}]},
            format="json",
        )
        foreign_order = self.client.post(
            "/api/v1/orders/", {"contact": self.contact.pk}, format="json"
        ).data["id"]

        self.client.force_authenticate(self.partner2)
        response = self.client.patch(
            f"{PARTNER_ORDERS_URL}{foreign_order}/",
            {"status": "confirmed"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class PartnerStatusUpdateTests(PartnerOrdersBase):
    def test_status_update_sends_email_to_buyer(self):
        order_id = self._place_order()
        mail.outbox.clear()
        self.client.force_authenticate(self.partner1)

        response = self.client.patch(
            f"{PARTNER_ORDERS_URL}{order_id}/", {"status": "confirmed"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "confirmed")
        self.assertEqual(response.data["status_display"], "Подтверждён")

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["buyer@example.com"])
        self.assertIn("Подтверждён", mail.outbox[0].body)

    def test_cannot_set_new_or_basket_status(self):
        order_id = self._place_order()
        self.client.force_authenticate(self.partner1)
        for wrong_status in ("new", "basket"):
            response = self.client.patch(
                f"{PARTNER_ORDERS_URL}{order_id}/",
                {"status": wrong_status},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_terminal_status_is_final(self):
        order_id = self._place_order()
        order = Order.objects.get(pk=order_id)
        services.change_status(order, Order.Status.DELIVERED)
        mail.outbox.clear()

        self.client.force_authenticate(self.partner1)
        response = self.client.patch(
            f"{PARTNER_ORDERS_URL}{order_id}/", {"status": "canceled"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cancel_returns_goods_to_stock(self):
        order_id = self._place_order()
        self.offer1.refresh_from_db()
        self.offer2.refresh_from_db()
        self.assertEqual(self.offer1.quantity, 8)  # 10 - 2 после оформления
        self.assertEqual(self.offer2.quantity, 9)  # 10 - 1 после оформления
        mail.outbox.clear()

        self.client.force_authenticate(self.partner1)
        response = self.client.patch(
            f"{PARTNER_ORDERS_URL}{order_id}/", {"status": "canceled"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.offer1.refresh_from_db()
        self.offer2.refresh_from_db()
        self.assertEqual(self.offer1.quantity, 10)
        self.assertEqual(self.offer2.quantity, 10)
