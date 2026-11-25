#!/bin/sh
# Точка входа контейнера: миграции, опциональные демо-данные, затем CMD.
set -e

echo "Orders Platform: применяем миграции..."
python manage.py migrate --noinput

if [ "$LOAD_DEMO" = "1" ]; then
    echo "Orders Platform: загружаем демо-данные..."
    python manage.py load_demo
fi

exec "$@"
