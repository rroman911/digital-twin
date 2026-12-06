"""WSGI entry point for the hosted service."""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "twin.settings_hosted")
application = get_wsgi_application()
