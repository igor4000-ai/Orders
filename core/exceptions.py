"""Кастомный обработчик исключений DRF.

Сервисный слой бросает django.core.exceptions.ValidationError —
он удобен и совместим с админкой/командами. DRF-вьюхи по умолчанию
такое исключение не обрабатывают (получился бы HTTP 500), поэтому
здесь оно превращается в аккуратный ответ 400.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import exception_handler as drf_exception_handler


def exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError) and not isinstance(
        exc, DRFValidationError
    ):
        messages = getattr(exc, "messages", None) or [str(exc)]
        drf_exc = DRFValidationError(detail="; ".join(messages))
        return drf_exception_handler(drf_exc, context)
    return drf_exception_handler(exc, context)
