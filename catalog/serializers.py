"""Сериализаторы каталога."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from catalog.models import Category, Product, ProductInfo, ProductParameter, Shop


class ShopSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shop
        fields = ("id", "name", "url", "state")


class ShopMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shop
        fields = ("id", "name")


class CategorySerializer(serializers.ModelSerializer):
    products_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ("id", "name", "products_count")


class ProductBriefSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)

    class Meta:
        model = Product
        fields = ("id", "name", "category")


class ParameterValueSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="parameter.name", read_only=True)

    class Meta:
        model = ProductParameter
        fields = ("name", "value")


class ProductInfoSerializer(serializers.ModelSerializer):
    """Предложение магазина (строка каталога)."""

    product = ProductBriefSerializer(read_only=True)
    shop = ShopMiniSerializer(read_only=True)
    parameters = ParameterValueSerializer(many=True, read_only=True)

    class Meta:
        model = ProductInfo
        fields = (
            "id",
            "name",
            "model",
            "price",
            "price_rrc",
            "quantity",
            "product",
            "shop",
            "parameters",
        )


class ProductInfoDetailSerializer(ProductInfoSerializer):
    """Карточка предложения: добавляет предложения других магазинов."""

    offers = serializers.SerializerMethodField()

    class Meta(ProductInfoSerializer.Meta):
        fields = ProductInfoSerializer.Meta.fields + ("offers",)

    @extend_schema_field(ProductInfoSerializer(many=True))
    def get_offers(self, obj):
        others = (
            ProductInfo.objects.filter(product_id=obj.product_id, shop__state=True)
            .exclude(pk=obj.pk)
            .select_related("shop", "product__category")
            .prefetch_related("parameters__parameter")
        )
        return ProductInfoSerializer(others, many=True).data


class PartnerStateSerializer(serializers.Serializer):
    """Тело запроса переключения приёма заказов."""

    state = serializers.BooleanField()
