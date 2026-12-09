from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .demo import PREFIX
from .models import Production, Run


class PublicDemoTests(TestCase):
    def test_is_opt_in(self):
        with patch.dict("os.environ",{"DJANGO_DEMO":"0"}):
            self.assertEqual(self.client.get(reverse("demo")).status_code,404)
            self.assertContains(self.client.get(reverse("login")), "Вход в систему")

    @patch.dict("os.environ",{"DJANGO_DEMO":"1"})
    def test_judge_gets_private_results_with_no_registration(self):
        url=reverse("demo")
        self.assertRedirects(self.client.get("/"),"/login/?next=/",fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/login/?next=/"),url)
        self.assertRedirects(self.client.get(reverse("register")),url)
        self.assertContains(self.client.get(url),"Попробовать без регистрации")
        self.assertFalse(Production.objects.exists())
        self.assertEqual(Client(enforce_csrf_checks=True).post(url).status_code,403)
        response=self.client.post(url,follow=True)
        self.assertContains(response,"Диаграмма спагетти")
        a=Run.objects.get()
        self.assertRedirects(self.client.post(url),reverse("dashboard",args=[a.pk]))
        self.assertEqual(Run.objects.count(),1)
        self.assertFalse(a.scenario.project.owner.has_usable_password())
        self.assertEqual(a.horizon,1200)
        self.assertEqual(a.snapshot["distance_mode"],"coordinates")
        self.assertEqual(a.snapshot["units_per_meter"],12)
        other=Client()
        self.assertContains(other.post(url,follow=True),"Карта узких мест")
        b=Run.objects.exclude(pk=a.pk).get()
        self.assertNotEqual(b.scenario.project.owner_id,a.scenario.project.owner_id)
        self.assertEqual(other.get(reverse("dashboard",args=[a.pk])).status_code,404)
        self.assertEqual(other.get(reverse("editor",args=[a.scenario_id])).status_code,404)
        self.assertEqual(self.client.get(reverse("dashboard",args=[b.pk])).status_code,404)

    @patch.dict("os.environ",{"DJANGO_DEMO":"1"})
    def test_guest_creation_limit_and_safe_cleanup(self):
        self.client.post(reverse("demo"))
        a=Run.objects.get()
        old=a.scenario.project.owner
        for n in range(5):
            self.client.post(reverse("create"),{"name":f"Модель {n}"})
        self.assertEqual(self.client.post(reverse("create")).status_code,429)
        self.assertEqual(Production.objects.filter(owner=old).count(),6)
        User=get_user_model()
        real=User.objects.create_user(username=PREFIX+"human",password="only-a-test")
        User.objects.filter(pk__in=[old.pk,real.pk]).update(date_joined=timezone.now()-timedelta(days=2))
        call_command("clear_demo_guests",stdout=StringIO())
        self.assertTrue(User.objects.filter(pk=old.pk).exists())
        call_command("clear_demo_guests","--apply",stdout=StringIO())
        self.assertFalse(User.objects.filter(pk=old.pk).exists())
        self.assertTrue(User.objects.filter(pk=real.pk).exists())
        self.assertFalse(Production.objects.exists())
