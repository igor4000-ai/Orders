"""Сериализаторы аккаунтов."""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from accounts.models import Contact

User = get_user_model()


class RegisterSerializer(serializers.Serializer):
    """Регистрация: покупатель или магазин."""

    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True, style={"input_type": "password"}, max_length=128
    )
    first_name = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    company = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    position = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    type = serializers.ChoiceField(choices=User.Types.choices, default=User.Types.BUYER)

    def validate_email(self, value: str) -> str:
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "Пользователь с таким email уже зарегистрирован"
            )
        return value

    def validate(self, attrs):
        # Полная проверка пароля (в т.ч. похожесть на email и имя).
        from django.core.exceptions import ValidationError as DjangoValidationError

        probe = User(
            email=attrs["email"],
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
        )
        try:
            validate_password(attrs["password"], user=probe)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages})
        return attrs

    def create(self, validated_data):
        from accounts.services import register_user

        return register_user(**validated_data)


class ConfirmEmailSerializer(serializers.Serializer):
    """Подтверждение email по токену из письма."""

    email = serializers.EmailField()
    token = serializers.CharField(max_length=64)


class PasswordResetSerializer(serializers.Serializer):
    """Запрос сброса пароля (новый пароль высылается на email)."""

    email = serializers.EmailField()


class ContactSerializer(serializers.ModelSerializer):
    address = serializers.ReadOnlyField()

    class Meta:
        model = Contact
        fields = (
            "id",
            "city",
            "street",
            "house",
            "apartment",
            "phone",
            "address",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class UserSerializer(serializers.ModelSerializer):
    """Профиль пользователя (email и тип неизменяемы)."""

    contacts = ContactSerializer(many=True, read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "company",
            "position",
            "type",
            "is_active",
            "date_joined",
            "contacts",
        )
        read_only_fields = ("id", "email", "type", "is_active", "date_joined")
