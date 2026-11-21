"""Тесты регистрации, подтверждения email, входа и сброса пароля."""

from django.contrib.auth import get_user_model
from django.core import mail
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import ConfirmEmailToken

User = get_user_model()

REGISTER_URL = "/api/v1/auth/register/"
CONFIRM_URL = "/api/v1/auth/confirm/"
TOKEN_URL = "/api/v1/auth/token/"
RESET_URL = "/api/v1/auth/password-reset/"


class RegistrationTests(APITestCase):
    def test_register_sends_confirmation_email(self):
        response = self.client.post(
            REGISTER_URL,
            {
                "email": "new@example.com",
                "password": "Sup3rSecret123",
                "first_name": "Иван",
                "last_name": "Тестов",
                "type": "buyer",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="new@example.com")
        # До подтверждения вход невозможен
        self.assertFalse(user.is_active)

        # Письмо с токеном отправлено (Celery в тестах работает синхронно)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["new@example.com"])
        token = ConfirmEmailToken.objects.get(user=user)
        self.assertIn(token.token, mail.outbox[0].body)

    def test_register_duplicate_email_fails(self):
        User.objects.create_user(email="dup@example.com", password="Sup3rSecret123")
        response = self.client.post(
            REGISTER_URL,
            {"email": "dup@example.com", "password": "AnotherPass456"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_register_weak_password_rejected(self):
        response = self.client.post(
            REGISTER_URL,
            {"email": "weak@example.com", "password": "12345678"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)

    def test_register_as_shop_type(self):
        response = self.client.post(
            REGISTER_URL,
            {
                "email": "shop-new@example.com",
                "password": "Sup3rSecret123",
                "type": "shop",
                "company": "ООО «Ромашка»",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email="shop-new@example.com")
        self.assertEqual(user.type, User.Types.SHOP)


class ConfirmEmailTests(APITestCase):
    def _register(self, email="confirm@example.com"):
        self.client.post(
            REGISTER_URL,
            {"email": email, "password": "Sup3rSecret123"},
            format="json",
        )
        user = User.objects.get(email=email)
        token = ConfirmEmailToken.objects.get(user=user)
        return user, token

    def test_confirm_activates_user_and_deletes_token(self):
        user, token = self._register()
        response = self.client.post(
            CONFIRM_URL,
            {"email": user.email, "token": token.token},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertFalse(ConfirmEmailToken.objects.filter(user=user).exists())

    def test_confirm_wrong_token_fails(self):
        user, _ = self._register()
        response = self.client.post(
            CONFIRM_URL,
            {"email": user.email, "token": "wrong-token"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_login_works_only_after_confirmation(self):
        user, token = self._register()
        # До подтверждения — отказ
        response = self.client.post(
            TOKEN_URL,
            {"email": user.email, "password": "Sup3rSecret123"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.post(
            CONFIRM_URL, {"email": user.email, "token": token.token}, format="json"
        )
        # После подтверждения — пара токенов
        response = self.client.post(
            TOKEN_URL,
            {"email": user.email, "password": "Sup3rSecret123"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)


class PasswordResetTests(APITestCase):
    def test_password_reset_sends_new_password(self):
        user = User.objects.create_user(
            email="reset@example.com", password="OldPass12345", is_active=True
        )
        response = self.client.post(
            RESET_URL, {"email": user.email}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        # Извлекаем новый пароль из письма (первая непустая строка после заголовка)
        lines = [line.strip() for line in mail.outbox[0].body.splitlines()]
        header_index = next(
            i for i, line in enumerate(lines) if "новый пароль" in line.lower()
        )
        new_password = next(line for line in lines[header_index + 1 :] if line)

        response = self.client.post(
            TOKEN_URL, {"email": user.email, "password": new_password}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_password_reset_unknown_email_does_not_leak(self):
        response = self.client.post(
            RESET_URL, {"email": "nobody@example.com"}, format="json"
        )
        # Одинаковый ответ, чтобы не раскрывать занятость email
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)
