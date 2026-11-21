"""Тесты корзины: добавление, изменение количества, удаление, проверки склада."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import Category, Product, ProductInfo, Shop
from orders.models import Order

User = get_user_model()

BASKET_URL = "/api/v1/basket/"


class BasketTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="buyer@example.com", password="Sup3rSecret123", is_active=True
        )
        self.client.force_authenticate(self.user)

        self.shop = Shop.objects.create(name="Магазин")
        category = Category.objects.create(name="Смартфоны")
        product = Product.objects.create(name="Apple iPhone 15", category=category)
        self.offer = ProductInfo.objects.create(
            product=product,
            shop=self.shop,
            external_id="101",
            name="iPhone 15, чёрный",
            model="Apple iPhone 15",
            price=Decimal("100.00"),
            quantity=5,
        )

    def test_basket_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(BASKET_URL)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_add_and_get_basket(self):
        response = self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 2}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], "basket")
        self.assertEqual(len(response.data["items"]), 1)
        item = response.data["items"][0]
        self.assertEqual(item["quantity"], 2)
        self.assertEqual(item["total"], "200.00")
        self.assertEqual(response.data["total_sum"], "200.00")

        response = self.client.get(BASKET_URL)
        self.assertEqual(response.data["total_sum"], "200.00")

    def test_add_accumulates_quantity(self):
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 1}]},
            format="json",
        )
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 2}]},
            format="json",
        )
        response = self.client.get(BASKET_URL)
        self.assertEqual(len(response.data["items"]), 1)
        self.assertEqual(response.data["items"][0]["quantity"], 3)

    def test_add_exceeding_stock_rejected(self):
        response = self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 6}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        basket = Order.objects.get(user=self.user, status=Order.Status.BASKET)
        self.assertEqual(basket.items.count(), 0)

    def test_add_product_of_inactive_shop_rejected(self):
        self.shop.state = False
        self.shop.save()
        response = self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_add_unknown_product_rejected(self):
        response = self.client.post(
            BASKET_URL,
            {"items": [{"product_info": 999999, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_quantity(self):
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 1}]},
            format="json",
        )
        item_id = self.client.get(BASKET_URL).data["items"][0]["id"]

        response = self.client.put(
            BASKET_URL, {"items": [{"id": item_id, "quantity": 4}]}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["items"][0]["quantity"], 4)

    def test_update_cannot_exceed_stock(self):
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 1}]},
            format="json",
        )
        item_id = self.client.get(BASKET_URL).data["items"][0]["id"]

        response = self.client.put(
            BASKET_URL, {"items": [{"id": item_id, "quantity": 99}]}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_foreign_item_rejected(self):
        other = User.objects.create_user(
            email="other@example.com", password="Sup3rSecret123", is_active=True
        )
        other_basket, _ = Order.objects.get_or_create(
            user=other, status=Order.Status.BASKET
        )
        from orders.models import OrderItem

        foreign_item = OrderItem.objects.create(
            order=other_basket, product_info=self.offer, quantity=1
        )
        response = self.client.put(
            BASKET_URL,
            {"items": [{"id": foreign_item.pk, "quantity": 2}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_remove_items_and_clear_basket(self):
        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 1}]},
            format="json",
        )
        item_id = self.client.get(BASKET_URL).data["items"][0]["id"]

        response = self.client.delete(BASKET_URL, {"items": [item_id]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["items"]), 0)

        self.client.post(
            BASKET_URL,
            {"items": [{"product_info": self.offer.pk, "quantity": 2}]},
            format="json",
        )
        response = self.client.delete(BASKET_URL)  # без body — очистка
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["items"]), 0)

    def test_remove_unknown_items_rejected(self):
        response = self.client.delete(BASKET_URL, {"items": [42]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
