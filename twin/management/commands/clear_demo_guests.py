from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from twin.demo import PREFIX


class Command(BaseCommand):
    help = "Определяет просроченные гостевые аккаунты. Для удаления укажите --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        old = get_user_model().objects.filter(username__startswith=PREFIX,
                                             password__startswith="!",
                                             date_joined__lt=timezone.now()-timedelta(days=1),
                                             is_staff=False,is_superuser=False)
        count = old.count()
        if options["apply"]:
            old.delete()
        self.stdout.write(f"Просроченных гостевых записей: {count}; удаление: {'да' if options['apply'] else 'нет'}.")
