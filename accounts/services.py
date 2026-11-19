"""Бизнес-логика регистрации, подтверждения email и сброса пароля."""

import secrets

from django.core.exceptions import ValidationError

from accounts.models import ConfirmEmailToken, User
from core import emails


def register_user(*, email: str, password: str, **extra_fields) -> User:
    """Создать неактивного пользователя и отправить письмо с токеном."""
    if User.objects.filter(email__iexact=email).exists():
        raise ValidationError(
            {"email": "Пользователь с таким email уже зарегистрирован"}
        )
    user = User.objects.create_user(
        email=email, password=password, is_active=False, **extra_fields
    )
    token = ConfirmEmailToken.issue(user)
    emails.send_registration_confirmation(user, token.token)
    return user


def confirm_email(*, email: str, token: str) -> User:
    """Активировать учётную запись по токену из письма."""
    user = User.objects.filter(email__iexact=email).first()
    token_valid = user is not None and ConfirmEmailToken.objects.filter(
        user=user, token=token
    ).exists()
    if not token_valid:
        raise ValidationError("Неверный email или токен подтверждения")
    ConfirmEmailToken.objects.filter(user=user).delete()
    user.is_active = True
    user.save(update_fields=["is_active"])
    return user


def reset_password(*, email: str) -> None:
    """Сгенерировать и выслать новый пароль (если пользователь существует).

    Ответ одинаков в любом случае, чтобы не раскрывать занятость email.
    """
    user = User.objects.filter(email__iexact=email, is_active=True).first()
    if user is None:
        return
    new_password = secrets.token_urlsafe(10)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    emails.send_password_reset(user, new_password)
