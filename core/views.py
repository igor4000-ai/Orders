"""Служебные представления."""

from drf_spectacular.utils import extend_schema, OpenApiTypes
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@extend_schema(
    responses={200: OpenApiTypes.OBJECT},
    description="Сводка разделов API",
)
@api_view(["GET"])
@permission_classes([AllowAny])
def api_root(request):
    """Сводка разделов API (корень — /api/)."""
    return Response(
        {
            "catalog": {
                "shops": "/api/v1/catalog/shops/",
                "categories": "/api/v1/catalog/categories/",
                "products": "/api/v1/catalog/products/?shop_id=&category_id=&q=",
                "product_detail": "/api/v1/catalog/products/{id}/",
            },
            "auth": {
                "register": "/api/v1/auth/register/",
                "confirm_email": "/api/v1/auth/confirm/",
                "token_obtain_pair": "/api/v1/auth/token/",
                "token_refresh": "/api/v1/auth/token/refresh/",
                "password_reset": "/api/v1/auth/password-reset/",
            },
            "account": {
                "profile": "/api/v1/account/me/",
                "contacts": "/api/v1/account/contacts/",
            },
            "orders": {
                "basket": "/api/v1/basket/",
                "orders": "/api/v1/orders/",
                "order_detail": "/api/v1/orders/{id}/",
            },
            "partner": {
                "state": "/api/v1/partner/state/",
                "price_list_upload": "/api/v1/partner/price-list/",
                "price_list_export": "/api/v1/partner/export/",
                "orders": "/api/v1/partner/orders/?status=",
                "order_status": "/api/v1/partner/orders/{id}/",
            },
            "docs": {
                "swagger_ui": "/api/docs/",
                "openapi_schema": "/api/schema/",
                "admin": "/admin/",
            },
        }
    )
