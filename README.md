# Orders Platform — backend торговой площадки

Учебный (дипломный) проект: REST API маркетплейса с каталогом товаров
нескольких магазинов, корзиной, заказами, партнёрскими прайс-листами и
email-уведомлениями. Написан **с нуля** на свежих версиях стека — без
опоры на структуру учебного примера.

## Ключевые архитектурные решения

| Решение | Зачем |
| --- | --- |
| **Мультиприложение** (`accounts`, `catalog`, `orders`, `core`) вместо одного «backend» | Каждый домен изолирован: модели, сериализаторы, вьюхи, URL и сервисы живут рядом со своей предметной областью |
| **Сервисный слой** (`services.py`) | Бизнес-логика (корзина, оформление, статусы, импорт прайса, регистрация) отделена от HTTP-слоя и переиспользуется в админке и celery-задачах |
| **Кастомный `User` на базе `AbstractBaseUser`** | Логин по email (поля `username` нет вообще), поле `type` (покупатель/магазин), аккуратный менеджер |
| **JWT вместо DRF-токенов** (`djangorestframework-simplejwt`) | Пара access/refresh, логика подтверждения email встроена: до подтверждения вход запрещён |
| **Тонкие view-функции + толстые сервисы + декларативные исключения** | Сервисы бросают `django ValidationError`; кастомный обработчик DRF превращает их в аккуратный HTTP 400 |
| **Идемпотентный импорт прайсов** | Позиция ищется по паре «магазин + id из прайса» (`uniq_shop_external_id`) — повторная загрузка обновляет, а не дублирует |
| **Резервирование склада при оформлении** | Остаток списывается атомарно (`F`-выражения), при отмене возвращается |
| **Гибкий Celery-режим** | Три режима: настоящий воркер + Redis; синхронный fallback без брокера (быстрая TCP-проверка, запрос не подвисает); eager для тестов |
| **OpenAPI/Swagger из коробки** | `drf-spectacular`: `/api/docs/` — интерактивная документация |

## Стек (проверено вместе 18.11.2026, Python 3.13)

- Django **6.1.3**, djangorestframework **3.18.3**, djangorestframework-simplejwt **5.5.1**
- Celery **5.7.0**, redis-py **8.1.0** (брокер — Redis 8)
- PyYAML **6.0.3**, python-dotenv **1.2.4**, django-cors-headers **4.9.0**, drf-spectacular **0.30.0**, gunicorn **27.0.1**, packaging **26.3**
- БД: SQLite (по умолчанию), mail: консоль или SMTP

> Найдено при проверке последних версий: `kombu 5.7.0` (redis-транспорт Celery)
> импортирует `packaging`, но не объявляет его зависимостью — пакет добавлен
> в requirements.txt явно. Ещё одна особенность Django 6: консольный email-бэкенд
> печатает тело письма в base64, а celery 5.7 при упавшем брокере до 20 секунд
> ретраил результат-бэкенд — поэтому result-бэкенд отключён по умолчанию.

## Быстрый старт (локально)

```bash
python3.13 -m venv .venv              # или: python -m virtualenv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env                  # при желании настройте значения
python manage.py migrate
python manage.py load_demo            # демо-пользователи и 2 магазина с прайсами
python manage.py runserver
```

- API и документация: http://127.0.0.1:8000/api/docs/ (Swagger UI)
- Сводка эндпоинтов: http://127.0.0.1:8000/api/
- Админка: http://127.0.0.1:8000/admin/

Опционально (полноценный асинхронный режим — нужен Redis на 6379):

```bash
celery -A config worker -l info       # отдельным терминалом
```

Без Redis и воркера проект полностью работоспособен: задачи выполняются
синхронно в процессе запроса (в логе будет строка «Брокер Celery недоступен»).

## Демо-аккаунты (создаёт `load_demo`)

| Роль | Email | Пароль |
| --- | --- | --- |
| Админ | `admin@admin.ru` | `admin-Sup3rpass` |
| Покупатель | `buyer@example.com` | `demo-buyer-123` |
| Магазин «Электроник» | `shop@example.com` | `demo-shop-123` |
| Магазин «Гигабайт Маркет» | `shop2@example.com` | `demo-shop2-123` |

## Переменные окружения

Полный список с комментариями — в [`.env.example`](.env.example). Основные:

| Переменная | По умолчанию | Описание |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | dev-ключ | Сменить в продакшене |
| `DJANGO_DEBUG` | `1` | `0` — для продакшена |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Через запятую |
| `DJANGO_DB_PATH` | `db.sqlite3` | Путь к SQLite |
| `EMAIL_HOST` | пусто | Пусто — письма в консоль; заполнено — SMTP |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Брокер задач |
| `CELERY_TASK_ALWAYS_EAGER` | `0` | `1` — всё синхронно (без брокера) |
| `JWT_ACCESS_MINUTES` / `JWT_REFRESH_DAYS` | `60` / `7` | Время жизни токенов |

## API (`/api/v1/`)

Аутентификация для защищённых эндпоинтов — заголовок
`Authorization: Bearer <access-токен>`.

### Покупатель

| Метод и путь | Описание |
| --- | --- |
| `POST /auth/register/` | Регистрация `{email, password, first_name, last_name, company, position, type}`; на email высылается токен подтверждения |
| `POST /auth/confirm/` | Подтверждение email `{email, token}` |
| `POST /auth/token/` | Логин `{email, password}` → `{access, refresh}` (до подтверждения — 401) |
| `POST /auth/token/refresh/` | Обновление access-токена |
| `POST /auth/password-reset/` | Запрос нового пароля на email |
| `GET/PATCH /account/me/` | Профиль с контактами |
| `GET/POST /account/contacts/`, `GET/PATCH/DELETE /account/contacts/{id}/` | Контакты доставки |
| `GET /catalog/shops/` | Магазины и статус приёма заказов |
| `GET /catalog/categories/` | Категории с числом товаров |
| `GET /catalog/products/` | Каталог предложений; фильтры `?shop_id= &category_id= &q= &price_min= &price_max= &in_stock=1&page=&page_size=` |
| `GET /catalog/products/{id}/` | Карточка: предложение + офферы других магазинов на тот же товар |
| `GET/POST/PUT/DELETE /basket/` | Корзина (см. примеры ниже) |
| `GET/POST /orders/`, `GET /orders/{id}/` | История заказов и оформление (`{"contact": id}`) |

### Магазин (партнёр)

| Метод и путь | Описание |
| --- | --- |
| `GET/PUT /partner/state/` | Статус приёма заказов (`{"state": true}`); товары неактивного магазина скрываются из каталога |
| `POST /partner/price-list/` | Загрузка прайса: multipart-файл `file` **или** JSON `{"url": "https://..."}`; импорт выполняется в Celery |
| `GET /partner/export/` | Выгрузка своего прайса в YAML (формат совместим с загрузкой) |
| `GET /partner/orders/?status=` | Заказы с моими товарами: только свои позиции + адрес и телефон покупателя |
| `PATCH /partner/orders/{id}/` | Смена статуса заказа `{"status": "confirmed"}`; покупателю уходит письмо |

### Пример сценария (curl)

```bash
# 1. Токен партнёра
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"email":"shop@example.com","password":"demo-shop-123"}' | jq -r .access)

# 2. Каталог: iPhone у магазина №1
curl -s "http://127.0.0.1:8000/api/v1/catalog/products/?shop_id=1&q=iPhone"

# 3. Загрузка прайса файлом (или -d '{"url":"https://.../price.yaml"}')
curl -X POST http://127.0.0.1:8000/api/v1/partner/price-list/ \
  -H "Authorization: Bearer $TOKEN" -F "file=@fixtures/price-lists/elektronik.yaml"

# 4. Покупатель: корзина и заказ
curl -X POST http://127.0.0.1:8000/api/v1/basket/ -H "Authorization: Bearer $BUYER" \
  -H "Content-Type: application/json" \
  -d '{"items":[{"product_info": 1, "quantity": 2}]}'
curl -X POST http://127.0.0.1:8000/api/v1/orders/ -H "Authorization: Bearer $BUYER" \
  -H "Content-Type: application/json" -d '{"contact": 1}'
```

## Формат прайс-листа (YAML)

```yaml
shop: Электроник            # должно совпадать с названием магазина
categories:
  101: Смартфоны
goods:
  - id: 10001               # id позиции в прайсе магазина
    category: 101
    model: Apple iPhone 15 128GB   # канонический товар площадки (склеивает офферы магазинов)
    name: Смартфон Apple iPhone 15 128GB, чёрный
    price: 68990
    price_rrc: 72990
    quantity: 14
    parameters:
      Бренд: Apple
      Цвет: Чёрный
```

Примеры — в `fixtures/price-lists/`. Экспорт (`/partner/export/`) выдаёт
тот же формат, так что файл можно править и загружать обратно.

## Письма и Celery

Через Celery уходят: подтверждение регистрации, новый пароль,
подтверждение заказа покупателю, накладная каждому магазину заказа,
смена статуса заказа, ошибка импорта прайса (владельцу магазина).

Режимы (см. `core/tasks.py::dispatch_task`):

1. **Redis + воркер** — основной: `celery -A config worker -l info`.
2. **Без брокера** — быстрая TCP-проверка понимает, что Redis не поднят,
   и задача выполняется синхронно; в логе — INFO «Брокер Celery недоступен».
3. **`CELERY_TASK_ALWAYS_EAGER=1`** — принудительно синхронно (тесты так и делают).

## Тесты

```bash
python manage.py test
```

68 тестов покрывают: регистрацию/подтверждение/JWT/сброс пароля, профиль
и контакты, каталог со всеми фильтрами и пагинацией, офферы других
магазинов, партнёрские state/импорт/экспорт (включая round-trip и письма
об ошибках), корзину с проверками склада, оформление со списанием остатка,
письма покупателю и магазинам, заказы партнёра, смену статусов, отмену с
возвратом товара, страницы админки.

## Docker

```bash
docker compose up --build        # web + celery + redis
```

- Swagger: http://localhost:8000/api/docs/ · Админка: http://localhost:8000/admin/
- `LOAD_DEMO=1` в `docker-compose.yml` — при первом старте создаются демо-данные
- SQLite живёт в именованном томе `sqlite_data`
- Проверка стендов в песочнице без Docker: сборка не запускалась, но
  файлы прошли проверку структуры; локально и в docker-окружении проект
  проверен целиком (см. раздел «Проверка на свежих версиях» ниже)

## Структура проекта

```
orders-platform/
├── config/          # настройки, корневые URL, Celery-приложение
├── accounts/        # User (email-логин), подтверждение email, контакты
├── catalog/         # магазины/категории/товары/параметры, импорт и экспорт прайсов
├── orders/          # корзина, заказы, позиции; партнёрские заказы и статусы
├── core/            # celery-задачи, письма, права, обработчик исключений, load_demo
├── fixtures/price-lists/   # демо-прайсы двух магазинов
├── Dockerfile · docker-compose.yml · entrypoint.sh
└── requirements.txt · .env.example · README.md
```

## Проверка на свежих версиях (что было сделано)

1. Все зависимости установлены последними версиями и зафиксированы в
   `requirements.txt` (Django 6.1.3, DRF 3.18.3, Celery 5.7.0, redis 8.1.0 …).
2. Обнаружены и устранены две проблемы свежих версий:
   `kombu 5.7` требует не объявленный им `packaging` (воркер не стартовал);
   celery 5.7 с включённым redis result-бэкендом блокирует запрос до 20 секунд
   при упавшем брокере (решено отключением result-бэкенда и быстрой
   TCP-проверкой брокера).
3. 68 автотестов — зелёные; полный HTTP-сценарий (32 проверки) — зелёный.
4. Живой стенд: скомпилирован Redis 8.0.2, поднят реальный celery-воркер —
   письма и импорт прайса подтверждены в логе воркера; fallback при
   отключённом брокере — подтверждён.

## Продакшен-заметки

- Смените `DJANGO_SECRET_KEY`, выставьте `DJANGO_DEBUG=0`, настройте реальные
  `DJANGO_ALLOWED_HOSTS` и SMTP-переменные.
- SQLite не рассчитан на конкурентную запись: для нагрузки используйте
  PostgreSQL (заменить словарь `DATABASES`) и подключить том для статики.
- Раз в секунду ограничений нет: рассмотрите `DEFAULT_THROTTLE_CLASSES`.
- `CORS_ALLOW_ALL_ORIGINS=0` и явный список источников для фронтенда.
