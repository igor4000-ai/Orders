"""Маршруты приложения orders."""

from django.urls import path

from orders import views

urlpatterns = [
    path("basket/", views.BasketView.as_view(), name="basket"),
    path("orders/", views.OrdersView.as_view(), name="orders"),
    path("orders/<int:pk>/", views.OrderDetailView.as_view(), name="order-detail"),
    path("partner/orders/", views.PartnerOrderListView.as_view(), name="partner-orders"),
    path(
        "partner/orders/<int:pk>/",
        views.PartnerOrderStatusView.as_view(),
        name="partner-order-status",
    ),
]
