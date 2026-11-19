"""Маршруты приложения catalog (каталог + партнёрские операции с прайсами)."""

from django.urls import path

from catalog import views

urlpatterns = [
    # Публичный каталог
    path("catalog/shops/", views.ShopListView.as_view(), name="shops"),
    path("catalog/categories/", views.CategoryListView.as_view(), name="categories"),
    path("catalog/products/", views.ProductListView.as_view(), name="products"),
    path(
        "catalog/products/<int:pk>/",
        views.ProductDetailView.as_view(),
        name="product-detail",
    ),
    # Партнёрские операции
    path("partner/state/", views.PartnerStateView.as_view(), name="partner-state"),
    path(
        "partner/price-list/",
        views.PartnerPriceUploadView.as_view(),
        name="partner-price-list",
    ),
    path("partner/export/", views.PartnerExportView.as_view(), name="partner-export"),
]
