#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=twin.settings_hosted
python manage.py migrate --noinput
exec gunicorn twin.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 2 --timeout 90 --no-control-socket
