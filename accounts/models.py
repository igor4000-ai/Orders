"""Модели аккаунтов: пользователь, токен подтверждения email, контакты."""

import secrets

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    """Менеджер модели User: единственное поле для входа — email."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("email обязателен")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Суперпользователь должен иметь is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Суперпользователь должен иметь is_superuser=True")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Пользователь площадки: покупатель или сотрудник магазина.

    Ключевое отличие от примера: собственной модели пользователя —
    логином служит email, поле username отсутствует.
    """

    class Types(models.TextChoices):
        BUYER = "buyer", _("Покупатель")
        SHOP = "shop", _("Магазин (партнёр)")

    email = models.EmailField(_("email"), unique=True)
    first_name = models.CharField(_("имя"), max_length=64, blank=True)
    last_name = models.CharField(_("фамилия"), max_length=64, blank=True)
    company = models.CharField(_("компания"), max_length=64, blank=True)
    position = models.CharField(_("должность"), max_length=64, blank=True)
    type = models.CharField(
        _("тип учётной записи"),
        max_length=10,
        choices=Types.choices,
        default=Types.BUYER,
    )
    # До подтверждения email учётная запись неактивна (вход невозможен).
    is_active = models.BooleanField(_("активен"), default=True)
    is_staff = models.BooleanField(_("доступ в админ-панель"), default=False)
    date_joined = models.DateTimeField(_("дата регистрации"), default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        verbose_name = _("пользователь")
        verbose_name_plural = _("пользователи")
        ordering = ("email",)

    def __str__(self) -> str:
        return self.email

    def get_full_name(self) -> str:
        full_name = f"{self.first_name} {self.last_name}".strip()
        return full_name or self.email

    get_full_name.short_description = _("ФИО")

    @property
    def is_shop(self) -> bool:
        return self.type == self.Types.SHOP


class ConfirmEmailToken(models.Model):
    """Одноразовый токен подтверждения email при регистрации."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="email_tokens",
        verbose_name=_("пользователь"),
    )
    token = models.CharField(_("токен"), max_length=64, unique=True, db_index=True)
    created_at = models.DateTimeField(_("создан"), auto_now_add=True)

    class Meta:
        verbose_name = _("токен подтверждения email")
        verbose_name_plural = _("токены подтверждения email")

    def __str__(self) -> str:
        return f"подтверждение для {self.user_id}"

    @classmethod
    def issue(cls, user: "User") -> "ConfirmEmailToken":
        """Выдать пользователю новый токен, отозвав прежние."""
        cls.objects.filter(user=user).delete()
        return cls.objects.create(user=user, token=secrets.token_hex(32))


class Contact(models.Model):
    """Контактные данные для доставки заказа."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="contacts",
        verbose_name=_("пользователь"),
    )
    city = models.CharField(_("город"), max_length=64)
    street = models.CharField(_("улица"), max_length=128)
    house = models.CharField(_("дом"), max_length=16)
    apartment = models.CharField(_("квартира/офис"), max_length=16, blank=True)
    phone = models.CharField(_("телефон"), max_length=20)
    created_at = models.DateTimeField(_("создан"), auto_now_add=True)

    class Meta:
        verbose_name = _("контакт")
        verbose_name_plural = _("контакты")
        ordering = ("pk",)

    def __str__(self) -> str:
        return f"{self.user}: {self.address}"

    @property
    def address(self) -> str:
        parts = [self.city, self.street, f"д. {self.house}"]
        if self.apartment:
            parts.append(f"кв. {self.apartment}")
        return ", ".join(parts)
