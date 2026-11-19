"""Маршруты приложения accounts."""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from accounts import views

urlpatterns = [
    path("auth/register/", views.RegisterView.as_view(), name="register"),
    path("auth/confirm/", views.ConfirmEmailView.as_view(), name="confirm-email"),
    path(
        "auth/password-reset/",
        views.PasswordResetView.as_view(),
        name="password-reset",
    ),
    path("auth/token/", views.LoginView.as_view(), name="token-obtain-pair"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("account/me/", views.ProfileView.as_view(), name="profile"),
    path("account/contacts/", views.ContactListCreateView.as_view(), name="contacts"),
    path(
        "account/contacts/<int:pk>/",
        views.ContactDetailView.as_view(),
        name="contact-detail",
    ),
]
