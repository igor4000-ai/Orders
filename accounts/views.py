"""API аккаунтов: регистрация, подтверждение email, JWT, профиль, контакты."""

from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import generics, serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from accounts.models import Contact
from accounts.serializers import (
    ConfirmEmailSerializer,
    ContactSerializer,
    PasswordResetSerializer,
    RegisterSerializer,
    UserSerializer,
)
from accounts.services import confirm_email, register_user, reset_password

# Единый формат ответа «уведомление» для schema-документации.
_MESSAGE_RESPONSE = inline_serializer(
    name="MessageResponse",
    fields={
        "status": serializers.CharField(),
        "detail": serializers.CharField(),
    },
)


class RegisterView(generics.CreateAPIView):
    """Регистрация нового пользователя (покупателя или магазина).

    На email высылается одноразовый токен подтверждения.
    """

    serializer_class = RegisterSerializer
    permission_classes = (AllowAny,)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "status": "ok",
                "detail": (
                    f"Регистрация создана. Токен подтверждения отправлен "
                    f"на {user.email}; до подтверждения вход невозможен."
                ),
            },
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    request=ConfirmEmailSerializer,
    responses={
        200: _MESSAGE_RESPONSE,
        400: _MESSAGE_RESPONSE,
    },
    description="Подтверждение email по токену из письма.",
)
class ConfirmEmailView(APIView):
    """Подтверждение email: POST {"email": "...", "token": "..."}."""

    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = ConfirmEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = confirm_email(**serializer.validated_data)
        return Response(
            {
                "status": "ok",
                "detail": f"Email {user.email} подтверждён — теперь можно войти.",
            }
        )


@extend_schema(
    request=PasswordResetSerializer,
    responses={
        200: _MESSAGE_RESPONSE,
        400: _MESSAGE_RESPONSE,
    },
    description="Запрос нового пароля на email.",
)
class PasswordResetView(APIView):
    """Сброс пароля: на email высылается новый пароль (если найден)."""

    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reset_password(**serializer.validated_data)
        return Response(
            {
                "status": "ok",
                "detail": "Если email зарегистрирован, новый пароль отправлен письмом.",
            }
        )


class LoginView(TokenObtainPairView):
    """Вход: возвращает пару JWT-токенов (access + refresh) по email и паролю.

    Доступ разрешён только подтверждённым (активным) пользователям.
    """


class ProfileView(generics.RetrieveUpdateAPIView):
    """Профиль текущего пользователя: GET — просмотр, PUT/PATCH — правка."""

    serializer_class = UserSerializer
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        return self.request.user


class ContactListCreateView(generics.ListCreateAPIView):
    """Контакты доставки текущего пользователя: список и создание."""

    serializer_class = ContactSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return self.request.user.contacts.all()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ContactDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Конкретный контакт: просмотр, правка, удаление (только свой)."""

    serializer_class = ContactSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return self.request.user.contacts.all()
