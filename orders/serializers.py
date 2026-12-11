"""Сериализаторы корзины и заказов."""

from decimal import Decimal

from drf_spectacular.utils import extend_schema_field, inline_serializer
from rest_framework import serializers

from accounts.models import Contact
from accounts.serializers import ContactSerializer
from catalog.models import ProductInfo
from catalog.serializers import ProductInfoSerializer
from orders.models import Order, OrderItem


class OrderItemSerializer(serializers.ModelSerializer):
    """Позиция заказа с итоговой суммой."""

    product_info = ProductInfoSerializer(read_only=True)
    total = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = ("id", "product_info", "quantity", "total")

    def get_total(self, obj) -> str:
        return str(obj.total)


class OrderSerializer(serializers.ModelSerializer):
    """Заказ покупателя: со всеми позициями и итогом."""

    items = OrderItemSerializer(many=True, read_only=True)
    contact = ContactSerializer(read_only=True)
    total_sum = serializers.SerializerMethodField()
    status_display = serializers.CharField(
        source="get_status_display", read_only=True
    )

    class Meta:
        model = Order
        fields = (
            "id",
            "status",
            "status_display",
            "created_at",
            "updated_at",
            "contact",
            "items",
            "total_sum",
        )

    def get_total_sum(self, obj) -> str:
        return str(obj.total_sum)


# --- Входные данные для корзины -----------------------------------------

class BasketAddItemSerializer(serializers.Serializer):
    product_info = serializers.PrimaryKeyRelatedField(
        # Доступны только предложения активных магазинов.
        queryset=ProductInfo.objects.filter(shop__state=True),
    )
    quantity = serializers.IntegerField(min_value=1, max_value=1000, default=1)


class BasketAddSerializer(serializers.Serializer):
    items = BasketAddItemSerializer(many=True)


class BasketUpdateItemSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=1000)


class BasketUpdateSerializer(serializers.Serializer):
    items = BasketUpdateItemSerializer(many=True)


class BasketRemoveSerializer(serializers.Serializer):
    items = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=False
    )


class CheckoutSerializer(serializers.Serializer):
    """Оформление заказа: указывается контакт доставки."""

    contact = serializers.PrimaryKeyRelatedField(queryset=Contact.objects.all())

    def validate_contact(self, value):
        user = self.context["request"].user
        if value.user_id != user.pk:
            raise serializers.ValidationError("Этот контакт принадлежит другому пользователю")
        return value


# --- Представление заказа для магазина -----------------------------------

class PartnerOrderSerializer(OrderSerializer):
    """Заказ глазами магазина: только его позиции + данные для доставки."""

    items = serializers.SerializerMethodField()
    total_sum = serializers.SerializerMethodField()
    buyer = serializers.SerializerMethodField()

    class Meta(OrderSerializer.Meta):
        fields = OrderSerializer.Meta.fields + ("buyer",)

    @extend_schema_field(OrderItemSerializer(many=True))
    def get_items(self, obj):
        # partner_items — отфильтрованный prefetch из представления
        items = getattr(obj, "partner_items", None)
        if items is None:
            shop = self.context["shop"]
            items = obj.items.filter(product_info__shop=shop)
        return OrderItemSerializer(items, many=True).data

    def get_total_sum(self, obj) -> str:
        items = getattr(obj, "partner_items", None)
        if items is None:
            shop = self.context["shop"]
            items = obj.items.filter(product_info__shop=shop)
        return str(sum((item.total for item in items), Decimal("0")))

    @extend_schema_field(inline_serializer(
        name="BuyerInfo",
        fields={
            "email": serializers.EmailField(),
            "full_name": serializers.CharField(),
        },
    ))
    def get_buyer(self, obj):
        return {
            "email": obj.user.email,
            "full_name": obj.user.get_full_name(),
        }


class PartnerOrderStatusSerializer(serializers.Serializer):
    """Смена статуса заказа магазином."""

    status = serializers.ChoiceField(choices=Order.Status.choices)

    def validate_status(self, value):
        if value in (Order.Status.BASKET, Order.Status.NEW):
            raise serializers.ValidationError(
                "Назначать статусы «корзина» и «новый» нельзя"
            )
        return value
