"""API корзины и заказов (покупатель + партнёр)."""

from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import ProductInfo
from core.permissions import IsShopPartner
from orders import services
from orders.models import Order, OrderItem
from orders.serializers import (
    BasketAddSerializer,
    BasketRemoveSerializer,
    BasketUpdateSerializer,
    CheckoutSerializer,
    OrderSerializer,
    PartnerOrderSerializer,
    PartnerOrderStatusSerializer,
)

# Оптимизация выборки позиций вместе с заказом.
ITEMS_PREFETCH = Prefetch(
    "items",
    queryset=OrderItem.objects.select_related(
        "product_info__shop", "product_info__product__category"
    ).prefetch_related("product_info__parameters__parameter"),
)


@extend_schema(
    methods=["GET"],
    responses={200: OrderSerializer},
    description="Текущая корзина (создаётся пустой при первом обращении).",
)
@extend_schema(
    methods=["POST"],
    request=BasketAddSerializer,
    responses={201: OrderSerializer},
    description="Добавить позиции в корзину.",
)
@extend_schema(
    methods=["PUT"],
    request=BasketUpdateSerializer,
    responses={200: OrderSerializer},
    description="Изменить количества позиций.",
)
@extend_schema(
    methods=["DELETE"],
    request={
        "application/json": BasketRemoveSerializer,
    },
    responses={200: OrderSerializer},
    description="Удалить позиции или очистить корзину без body.",
)
class BasketView(APIView):
    """Корзина покупателя.

    GET    — текущая корзина (создаётся пустой при первом обращении);
    POST   — добавить позиции: {"items": [{"product_info": id, "quantity": n}]};
    PUT    — изменить количества: {"items": [{"id": позиция, "quantity": n}]};
    DELETE — удалить позиции: {"items": [id, ...]}; без body — очистить корзину.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        basket = services.get_basket(request.user)
        return Response(OrderSerializer(basket).data)

    def post(self, request):
        serializer = BasketAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        basket = services.add_to_basket(request.user, serializer.validated_data["items"])
        return Response(OrderSerializer(basket).data, status=status.HTTP_201_CREATED)

    def put(self, request):
        serializer = BasketUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        basket = services.update_basket_items(
            request.user, serializer.validated_data["items"]
        )
        return Response(OrderSerializer(basket).data)

    def delete(self, request):
        if request.data.get("items") is not None:
            serializer = BasketRemoveSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            services.remove_from_basket(request.user, serializer.validated_data["items"])
        else:
            services.clear_basket(request.user)
        basket = services.get_basket(request.user)
        return Response(OrderSerializer(basket).data)


@extend_schema(
    methods=["GET"],
    responses={200: OrderSerializer(many=True)},
    description="История заказов покупателя (корзина исключена).",
)
@extend_schema(
    methods=["POST"],
    request=CheckoutSerializer,
    responses={201: OrderSerializer},
    description="Оформить заказ из корзины.",
)
class OrdersView(APIView):
    """История заказов (GET) и оформление заказа (POST)."""

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        orders = (
            request.user.orders.exclude(status=Order.Status.BASKET)
            .select_related("contact")
            .prefetch_related(ITEMS_PREFETCH)
        )
        return Response(OrderSerializer(orders, many=True).data)

    def post(self, request):
        serializer = CheckoutSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        order = services.place_order(request.user, serializer.validated_data["contact"])
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


class OrderDetailView(APIView):
    """Детали своего заказа (корзины в истории нет)."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(
        responses={200: OrderSerializer},
        operation_id="order_detail",
    )
    def get(self, request, pk):
        order = get_object_or_404(
            request.user.orders.exclude(status=Order.Status.BASKET)
            .select_related("contact")
            .prefetch_related(ITEMS_PREFETCH),
            pk=pk,
        )
        return Response(OrderSerializer(order).data)


@extend_schema(
    responses={200: PartnerOrderSerializer(many=True)},
    description="Заказы моего магазина: только его позиции + данные доставки.",
)
class PartnerOrderListView(APIView):
    """Заказы моего магазина: только его позиции, с данными доставки.

    Поддерживается фильтр ?status=new|confirmed|assembled|sent|delivered|canceled
    """

    permission_classes = (IsAuthenticated, IsShopPartner)

    def get(self, request):
        shop = request.user.shops.first()
        queryset = (
            Order.objects.exclude(status=Order.Status.BASKET)
            .filter(items__product_info__shop=shop)
            .distinct()
            .select_related("user", "contact")
            .prefetch_related(
                Prefetch(
                    "items",
                    queryset=OrderItem.objects.filter(product_info__shop=shop)
                    .select_related(
                        "product_info__shop", "product_info__product__category"
                    )
                    .prefetch_related("product_info__parameters__parameter"),
                    to_attr="partner_items",
                )
            )
        )
        status_param = request.query_params.get("status", "").strip()
        if status_param:
            queryset = queryset.filter(status=status_param)
        orders = queryset.order_by("-created_at")
        serializer = PartnerOrderSerializer(
            orders, many=True, context={"request": request, "shop": shop}
        )
        return Response(serializer.data)


@extend_schema(
    request=PartnerOrderStatusSerializer,
    responses={200: PartnerOrderSerializer},
    description="Смена статуса заказа магазином.",
)
class PartnerOrderStatusView(APIView):
    """Смена статуса заказа: PATCH /partner/orders/{id}/ {"status": "..."}."""

    permission_classes = (IsAuthenticated, IsShopPartner)

    def patch(self, request, pk):
        shop = request.user.shops.first()
        order = (
            Order.objects.exclude(status=Order.Status.BASKET)
            .filter(pk=pk, items__product_info__shop=shop)
            .select_related("user", "contact")
            .prefetch_related(
                Prefetch(
                    "items",
                    queryset=OrderItem.objects.filter(product_info__shop=shop),
                    to_attr="partner_items",
                )
            )
            .first()
        )
        if order is None:
            return Response(
                {"detail": "Заказ не найден среди заказов вашего магазина."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = PartnerOrderStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_status(order, serializer.validated_data["status"])
        return Response(
            PartnerOrderSerializer(
                order, context={"request": request, "shop": shop}
            ).data
        )
