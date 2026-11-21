"""Тесты публичного каталога: списки, фильтры, пагинация, карточка товара."""

from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
)

PRODUCTS_URL = "/api/v1/catalog/products/"


def make_offer(shop, product, *, name, price, quantity=10, external_id, params=None):
    offer = ProductInfo.objects.create(
        product=product,
        shop=shop,
        external_id=external_id,
        name=name,
        model=product.name,
        price=Decimal(price),
        quantity=quantity,
    )
    for parameter_name, value in (params or {}).items():
        parameter, _ = Parameter.objects.get_or_create(name=parameter_name)
        ProductParameter.objects.create(
            product_info=offer, parameter=parameter, value=value
        )
    return offer


class CatalogListTests(APITestCase):
    def setUp(self):
        self.shop_on = Shop.objects.create(name="Активный магазин")
        self.shop_off = Shop.objects.create(name="Закрытый магазин", state=False)

        self.phones = Category.objects.create(name="Смартфоны")
        self.books = Category.objects.create(name="Книги")

        self.iphone = Product.objects.create(name="Apple iPhone 15", category=self.phones)
        self.pixel = Product.objects.create(name="Google Pixel 8", category=self.phones)
        self.novel = Product.objects.create(name="Мастер и Маргарита", category=self.books)

        make_offer(
            self.shop_on, self.iphone, name="iPhone 15, чёрный", price=68990,
            external_id="1", params={"Бренд": "Apple"},
        )
        make_offer(
            self.shop_on, self.pixel, name="Pixel 8, чёрный", price=59990,
            external_id="2",
        )
        # Товар закрытого магазина не должен показываться
        make_offer(
            self.shop_off, self.novel, name="Булгаков, подарок", price=990,
            external_id="3",
        )

    def test_shops_list(self):
        response = self.client.get("/api/v1/catalog/shops/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = {shop["name"]: shop["state"] for shop in response.data}
        self.assertEqual(names, {"Активный магазин": True, "Закрытый магазин": False})

    def test_categories_list_with_counts(self):
        response = self.client.get("/api/v1/catalog/categories/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        counts = {cat["name"]: cat["products_count"] for cat in response.data}
        self.assertEqual(counts["Смартфоны"], 2)
        self.assertEqual(counts["Книги"], 1)

    def test_products_hide_inactive_shops(self):
        response = self.client.get(PRODUCTS_URL, {"page_size": 100})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = [item["name"] for item in response.data["results"]]
        self.assertEqual(len(names), 2)
        self.assertNotIn("Булгаков, подарок", names)

    def test_products_include_parameters(self):
        response = self.client.get(PRODUCTS_URL, {"q": "iPhone"})
        item = response.data["results"][0]
        self.assertEqual(item["parameters"], [{"name": "Бренд", "value": "Apple"}])
        self.assertEqual(item["product"]["name"], "Apple iPhone 15")

    def test_filter_by_shop(self):
        response = self.client.get(
            PRODUCTS_URL, {"shop_id": self.shop_off.pk, "page_size": 100}
        )
        self.assertEqual(response.data["count"], 0)

    def test_filter_by_category(self):
        response = self.client.get(
            PRODUCTS_URL, {"category_id": self.phones.pk, "page_size": 100}
        )
        self.assertEqual(response.data["count"], 2)

    def test_search_by_query(self):
        response = self.client.get(PRODUCTS_URL, {"q": "pixel"})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["product"]["name"], "Google Pixel 8")

    def test_filter_by_price_range(self):
        response = self.client.get(
            PRODUCTS_URL, {"price_min": "59000", "price_max": "70000", "page_size": 100}
        )
        self.assertEqual(response.data["count"], 2)
        for item in response.data["results"]:
            self.assertGreaterEqual(Decimal(item["price"]), 59000)
            self.assertLessEqual(Decimal(item["price"]), 70000)

    def test_filter_in_stock(self):
        make_offer(
            self.shop_on, self.novel, name="Булгаков, в наличии", price=990,
            quantity=0, external_id="4",
        )
        response = self.client.get(PRODUCTS_URL, {"in_stock": "1", "page_size": 100})
        for item in response.data["results"]:
            self.assertGreater(item["quantity"], 0)

    def test_invalid_filter_value_returns_400(self):
        response = self.client.get(PRODUCTS_URL, {"shop_id": "abc"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_pagination_default_page_size(self):
        # 2 товара + создаём ещё 15 — проверяем дефолтный размер страницы 12
        for i in range(15):
            product = Product.objects.create(
                name=f"Товар {i}", category=self.books
            )
            make_offer(
                self.shop_on, product, name=f"Товар {i} в наличии", price=100 + i,
                external_id=f"bulk-{i}",
            )
        response = self.client.get(PRODUCTS_URL)
        self.assertEqual(len(response.data["results"]), 12)
        self.assertEqual(response.data["count"], 17)
        self.assertIsNotNone(response.data["next"])


class ProductDetailTests(APITestCase):
    def test_product_card_includes_other_shop_offers(self):
        shop1 = Shop.objects.create(name="Магазин 1")
        shop2 = Shop.objects.create(name="Магазин 2")
        shop3 = Shop.objects.create(name="Магазин 3 (закрыт)", state=False)
        category = Category.objects.create(name="Смартфоны")
        product = Product.objects.create(name="Apple iPhone 15", category=category)

        offer1 = make_offer(shop1, product, name="iPhone 15 у магазина 1", price=68990, external_id="1")
        make_offer(shop2, product, name="iPhone 15 у магазина 2", price=67990, external_id="1")
        # Закрытый магазин в офферах не показывается
        make_offer(shop3, product, name="iPhone 15 у магазина 3", price=65990, external_id="1")

        response = self.client.get(f"{PRODUCTS_URL}{offer1.pk}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        offer_names = [offer["shop"]["name"] for offer in response.data["offers"]]
        self.assertEqual(offer_names, ["Магазин 2"])

    def test_product_not_found(self):
        response = self.client.get(f"{PRODUCTS_URL}999999/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
