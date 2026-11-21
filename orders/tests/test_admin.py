"""Smoke-тесты админки: ключевые страницы открываются под суперпользователем."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from accounts.models import Contact
from catalog.models import Category, Product, ProductInfo, Shop
from orders.models import Order

User = get_user_model()


class AdminPagesTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            email="admin@admin.ru", password="admin-Sup3rpass"
        )
        buyer = User.objects.create_user(
            email="buyer@example.com", password="x", is_active=True
        )
        shop = Shop.objects.create(name="Магазин")
        category = Category.objects.create(name="Смартфоны")
        product = Product.objects.create(name="Apple iPhone 15", category=category)
        offer = ProductInfo.objects.create(
            product=product, shop=shop, external_id="1",
            name="iPhone 15", price=Decimal("100.00"), quantity=5,
        )
        contact = Contact.objects.create(
            user=buyer, city="Москва", street="Тверская", house="1", phone="+7"
        )
        cls.order = Order.objects.create(
            user=buyer, contact=contact, status=Order.Status.NEW
        )
        cls.order.items.create(product_info=offer, quantity=2)

    def setUp(self):
        self.client.force_login(self.admin)

    def _assert_page(self, url):
        response = self.client.get(url)
        self.assertEqual(
            response.status_code, 200, f"Страница {url} недоступна"
        )

    def test_dashboard_and_changelists(self):
        for url in (
            "/admin/",
            "/admin/accounts/user/",
            "/admin/accounts/confirmemailtoken/",
            "/admin/catalog/shop/",
            "/admin/catalog/category/",
            "/admin/catalog/product/",
            "/admin/catalog/productinfo/",
            "/admin/orders/order/",
        ):
            self._assert_page(url)

    def test_order_change_page_shows_status(self):
        response = self.client.get(f"/admin/orders/order/{self.order.pk}/change/")
        self.assertContains(response, "Новый")

    def test_user_add_page(self):
        # Форма создания пользователя (кастомная, с паролем)
        self._assert_page("/admin/accounts/user/add/")
