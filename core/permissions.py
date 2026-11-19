"""Права доступа, общие для приложений проекта."""

from rest_framework.permissions import BasePermission


class IsShopPartner(BasePermission):
    """Доступ для пользователей типа «магазин», у которых есть магазин."""

    message = "Доступно только пользователям-магазинам с привязанным магазином."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "is_shop", False)
            and user.shops.exists()
        )
