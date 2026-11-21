"""Тесты профиля и контактов доставки."""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Contact

User = get_user_model()

ME_URL = "/api/v1/account/me/"
CONTACTS_URL = "/api/v1/account/contacts/"


class ProfileTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="buyer@example.com",
            password="Sup3rSecret123",
            first_name="Пётр",
            is_active=True,
        )

    def test_me_requires_authentication(self):
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_shows_profile_with_contacts(self):
        Contact.objects.create(
            user=self.user, city="Москва", street="Тверская", house="1", phone="+7 900 000-00-00"
        )
        self.client.force_authenticate(self.user)
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "buyer@example.com")
        self.assertEqual(response.data["type"], "buyer")
        self.assertEqual(len(response.data["contacts"]), 1)
        self.assertEqual(response.data["contacts"][0]["city"], "Москва")

    def test_me_partial_update(self):
        self.client.force_authenticate(self.user)
        response = self.client.patch(
            ME_URL, {"first_name": "Пётр", "last_name": "Первый"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.last_name, "Первый")
        # email и тип неизменяемы
        response = self.client.patch(ME_URL, {"email": "hack@example.com"}, format="json")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "buyer@example.com")


class ContactTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="buyer@example.com", password="Sup3rSecret123", is_active=True
        )
        self.other = User.objects.create_user(
            email="other@example.com", password="Sup3rSecret123", is_active=True
        )
        self.client.force_authenticate(self.user)

    def test_contact_crud(self):
        payload = {
            "city": "Санкт-Петербург",
            "street": "Невский проспект",
            "house": "10",
            "apartment": "5",
            "phone": "+7 911 111-11-11",
        }
        response = self.client.post(CONTACTS_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        contact_id = response.data["id"]
        self.assertEqual(response.data["address"], "Санкт-Петербург, Невский проспект, д. 10, кв. 5")

        response = self.client.get(CONTACTS_URL)
        self.assertEqual(len(response.data), 1)

        response = self.client.patch(
            f"{CONTACTS_URL}{contact_id}/", {"phone": "+7 911 222-22-22"}, format="json"
        )
        self.assertEqual(response.data["phone"], "+7 911 222-22-22")

        response = self.client.delete(f"{CONTACTS_URL}{contact_id}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Contact.objects.filter(pk=contact_id).exists())

    def test_cannot_access_others_contacts(self):
        foreign = Contact.objects.create(
            user=self.other, city="Казань", street="Баумана", house="1", phone="+7"
        )
        response = self.client.get(f"{CONTACTS_URL}{foreign.pk}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        response = self.client.delete(f"{CONTACTS_URL}{foreign.pk}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Contact.objects.filter(pk=foreign.pk).exists())

    def test_contact_validation_requires_fields(self):
        response = self.client.post(CONTACTS_URL, {"city": "Москва"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("street", response.data)
        self.assertIn("phone", response.data)
