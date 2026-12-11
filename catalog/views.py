"""API каталога и партнёрских операций (прайс-листы, статус магазина)."""

from decimal import Decimal, InvalidOperation

from django.db.models import Count, Q
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema, inline_serializer, OpenApiTypes
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog import services
from catalog.models import Category, ProductInfo, Shop
from catalog.serializers import (
    CategorySerializer,
    PartnerStateSerializer,
    ProductInfoDetailSerializer,
    ProductInfoSerializer,
    ShopSerializer,
)
from core.permissions import IsShopPartner
from core.tasks import dispatch_task, import_price_list_task


class ProductPagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 100


def _product_queryset():
    """Базовый queryset предложений (только активные магазины)."""
    return (
        ProductInfo.objects.filter(shop__state=True)
        .select_related("product__category", "shop")
        .prefetch_related("parameters__parameter")
    )


class ShopListView(generics.ListAPIView):
    """Список магазинов — видно, кто принимает заказы."""

    permission_classes = (AllowAny,)
    serializer_class = ShopSerializer
    queryset = Shop.objects.all()


class CategoryListView(generics.ListAPIView):
    """Список категорий с количеством товаров."""

    permission_classes = (AllowAny,)
    serializer_class = CategorySerializer
    queryset = Category.objects.annotate(products_count=Count("products")).order_by("name")


class ProductListView(generics.ListAPIView):
    """Каталог предложений с фильтрами.

    Поддерживаемые параметры:
      shop_id, category_id — фильтры по магазину и категории;
      q — поиск по наименованию и модели;
      price_min, price_max — диапазон цены;
      in_stock=1 — только товары в наличии;
      page, page_size — пагинация (по умолчанию 12 на страницу).
    """

    permission_classes = (AllowAny,)
    serializer_class = ProductInfoSerializer
    pagination_class = ProductPagination

    def get_queryset(self):
        params = self.request.query_params

        def int_param(name):
            raw = params.get(name)
            if raw in (None, ""):
                return None
            try:
                return int(raw)
            except ValueError:
                raise ValidationError({name: "Должно быть целым числом"})

        def decimal_param(name):
            raw = params.get(name)
            if raw in (None, ""):
                return None
            try:
                return Decimal(raw)
            except InvalidOperation:
                raise ValidationError({name: "Должно быть числом"})

        queryset = _product_queryset()

        shop_id = int_param("shop_id")
        if shop_id is not None:
            queryset = queryset.filter(shop_id=shop_id)

        category_id = int_param("category_id")
        if category_id is not None:
            queryset = queryset.filter(product__category_id=category_id)

        price_min = decimal_param("price_min")
        if price_min is not None:
            queryset = queryset.filter(price__gte=price_min)

        price_max = decimal_param("price_max")
        if price_max is not None:
            queryset = queryset.filter(price__lte=price_max)

        search = params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(model__icontains=search)
                | Q(product__name__icontains=search)
            )

        if params.get("in_stock", "").strip().lower() in {"1", "true", "yes"}:
            queryset = queryset.filter(quantity__gt=0)

        return queryset.order_by("product__name", "price")


class ProductDetailView(generics.RetrieveAPIView):
    """Карточка предложения: включает офферы других магазинов на тот же товар."""

    permission_classes = (AllowAny,)
    serializer_class = ProductInfoDetailSerializer
    queryset = _product_queryset()


@extend_schema(
    methods=["GET"],
    responses={200: ShopSerializer},
    description="Текущий статус приёма заказов магазином.",
)
@extend_schema(
    methods=["PUT"],
    request=PartnerStateSerializer,
    responses={200: ShopSerializer},
    description="Переключить статус приёма заказов.",
)
class PartnerStateView(APIView):
    """Статус приёма заказов магазином: GET — текущий, PUT — переключить."""

    permission_classes = (IsAuthenticated, IsShopPartner)

    def get(self, request):
        shop = request.user.shops.first()
        return Response(ShopSerializer(shop).data)

    def put(self, request):
        shop = request.user.shops.first()
        serializer = PartnerStateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shop.state = serializer.validated_data["state"]
        shop.save(update_fields=["state"])
        return Response(ShopSerializer(shop).data)


@extend_schema(
    request={
        "multipart/form-data": inline_serializer(
            name="PriceListFileUpload",
            fields={"file": serializers.FileField(required=False)},
        ),
        "application/json": inline_serializer(
            name="PriceListUrlUpload",
            fields={"url": serializers.URLField(required=False)},
        ),
    },
    responses={
        200: inline_serializer(
            name="PriceListUploadResult",
            fields={
                "status": serializers.CharField(),
                "detail": serializers.CharField(),
            },
        ),
        400: inline_serializer(
            name="PriceListUploadError",
            fields={"detail": serializers.CharField()},
        ),
    },
    description="Загрузка прайс-листа: файл «file» (multipart) или JSON {\"url\": \"...\"}.",
)
class PartnerPriceUploadView(APIView):
    """Загрузка прайс-листа: файл «file» (multipart) или JSON {"url": "..."}.

    Импорт выполняется Celery-задачей; при недоступном брокере — синхронно.
    """

    permission_classes = (IsAuthenticated, IsShopPartner)

    def post(self, request):
        shop = request.user.shops.first()
        upload = request.FILES.get("file")
        url = (str(request.data.get("url")) if request.data.get("url") else "").strip()

        if bool(upload) == bool(url):
            return Response(
                {"detail": "Передайте ровно один источник: файл «file» или поле «url»."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        text = None
        if upload is not None:
            if upload.size > services.MAX_PRICE_LIST_SIZE:
                return Response(
                    {"detail": "Прайс-лист слишком большой (лимит 5 МБ)."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                text = upload.read().decode("utf-8")
            except UnicodeDecodeError:
                return Response(
                    {"detail": "Прайс-лист должен быть в кодировке UTF-8."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            try:
                services.validate_price_url(url)
            except services.PriceListError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            # Запоминаем адрес, чтобы обновляться по нему повторно (и из админки).
            shop.url = url
            shop.save(update_fields=["url"])

        dispatch_task(import_price_list_task, shop_id=shop.pk, url=url or None, text=text)
        return Response({"status": "ok", "detail": "Импорт прайс-листа запущен."})


@extend_schema(
    responses={(200, "text/yaml"): OpenApiTypes.BINARY},
    description="Выгрузка прайс-листа своего магазина в YAML.",
)
class PartnerExportView(APIView):
    """Выгрузка прайс-листа своего магазина в YAML (совместим с загрузкой)."""

    permission_classes = (IsAuthenticated, IsShopPartner)

    def get(self, request):
        shop = request.user.shops.first()
        yaml_text = services.export_price_list(shop)
        response = HttpResponse(yaml_text, content_type="text/yaml; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="price-list-{shop.pk}.yaml"'
        return response
