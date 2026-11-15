"""Корневые URL-адреса проекта."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
)

from core.views import api_root

urlpatterns = [
    path("admin/", admin.site.urls),
    # Короткая сводка всех разделов API
    path("api/", api_root, name="api-root"),
    # Версионированные маршруты приложений
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("catalog.urls")),
    path("api/v1/", include("orders.urls")),
    # OpenAPI-схема и Swagger UI
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
]
