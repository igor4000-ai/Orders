"""Команда предзагрузки демо-данными: пользователи, магазины, прайс-листы.

Идемпотентна: повторный запуск обновляет пароли/прайсы, не дублируя записи.
Использование: python manage.py load_demo
"""

from pathlib import Path

from django.core.management.base import BaseCommand

from accounts.models import User
from catalog import services
from catalog.models import Shop

FIXTURES_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "price-lists"

DEMO_USERS = [
    {
        "email": "admin@admin.ru",
        "password": "admin-Sup3rpass",
        "type": User.Types.BUYER,
        "first_name": "Администратор",
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "email": "buyer@example.com",
        "password": "demo-buyer-123",
        "type": User.Types.BUYER,
        "first_name": "Пётр",
        "last_name": "Покупателев",
    },
    {
        "email": "shop@example.com",
        "password": "demo-shop-123",
        "type": User.Types.SHOP,
        "first_name": "Эльдар",
        "last_name": "Электроников",
    },
    {
        "email": "shop2@example.com",
        "password": "demo-shop2-123",
        "type": User.Types.SHOP,
        "first_name": "Галина",
        "last_name": "Гигабайтова",
    },
]

DEMO_SHOPS = [
    {"name": "Электроник", "owner_email": "shop@example.com", "fixture": "elektronik.yaml"},
    {"name": "Гигабайт Маркет", "owner_email": "shop2@example.com", "fixture": "gigabayt-market.yaml"},
]


class Command(BaseCommand):
    help = "Создать демо-пользователей и загрузить демо-прайс-листы"

    def handle(self, *args, **options):
        users = {}
        for spec in DEMO_USERS:
            user, created = User.objects.get_or_create(
                email=spec["email"],
                defaults={
                    "type": spec["type"],
                    "first_name": spec.get("first_name", ""),
                    "last_name": spec.get("last_name", ""),
                    "is_staff": spec.get("is_staff", False),
                    "is_superuser": spec.get("is_superuser", False),
                },
            )
            user.set_password(spec["password"])
            user.is_active = True
            user.save()
            users[spec["email"]] = user
            self.stdout.write(
                f"  пользователь {spec['email']} — {'создан' if created else 'обновлён'}"
            )

        for spec in DEMO_SHOPS:
            shop, created = Shop.objects.get_or_create(name=spec["name"])
            shop.owner = users[spec["owner_email"]]
            shop.state = True
            shop.save()
            yaml_path = FIXTURES_DIR / spec["fixture"]
            goods_count = services.import_price_list(
                shop, yaml_path.read_text(encoding="utf-8")
            )
            self.stdout.write(
                f"  магазин «{shop.name}» — "
                f"{'создан' if created else 'обновлён'}, "
                f"загружено товаров: {goods_count}"
            )

        self.stdout.write(self.style.SUCCESS("Демо-данные готовы."))
        self.stdout.write("Доступы (email / пароль):")
        self.stdout.write("  админ:      admin@admin.ru / admin-Sup3rpass")
        self.stdout.write("  покупатель: buyer@example.com / demo-buyer-123")
        self.stdout.write("  магазин 1:  shop@example.com / demo-shop-123")
        self.stdout.write("  магазин 2:  shop2@example.com / demo-shop2-123")
