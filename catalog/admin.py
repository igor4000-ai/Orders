"""Админка каталога: магазины, категории, товары, предложения, параметры."""

from django.contrib import admin

from catalog.models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
)
from core.tasks import dispatch_task, import_price_list_task


class ProductParameterInline(admin.TabularInline):
    model = ProductParameter
    extra = 0


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ("name", "state", "owner", "offers_count", "url")
    list_filter = ("state",)
    search_fields = ("name", "owner__email")
    actions = ("update_price_from_url",)

    @admin.display(description="Предложений")
    def offers_count(self, obj):
        return obj.product_infos.count()

    @admin.action(description="Обновить прайс по сохранённой ссылке (url)")
    def update_price_from_url(self, request, queryset):
        started = 0
        for shop in queryset.exclude(url=""):
            dispatch_task(import_price_list_task, shop_id=shop.pk, url=shop.url)
            started += 1
        skipped = queryset.count() - started
        message = f"Импорт запущен для {started} магазинов."
        if skipped:
            message += f" Пропущено без ссылки: {skipped}."
        self.message_user(request, message)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "products_count")
    search_fields = ("name",)

    @admin.display(description="Товаров")
    def products_count(self, obj):
        return obj.products.count()


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "offers_count")
    list_filter = ("category",)
    search_fields = ("name",)

    @admin.display(description="Предложений")
    def offers_count(self, obj):
        return obj.infos.count()


@admin.register(ProductInfo)
class ProductInfoAdmin(admin.ModelAdmin):
    list_display = ("name", "shop", "product", "price", "quantity", "external_id")
    list_filter = ("shop",)
    search_fields = ("name", "model", "external_id", "product__name")
    inlines = (ProductParameterInline,)


@admin.register(Parameter)
class ParameterAdmin(admin.ModelAdmin):
    list_display = ("name", "values_count")
    search_fields = ("name",)

    @admin.display(description="Значений")
    def values_count(self, obj):
        return obj.values.count()
