#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=twin.settings_hosted
python -m pip install -r requirements-hosted.txt
python manage.py check --deploy --fail-level WARNING
python manage.py collectstatic --noinput
