from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .domain import run_model
from .models import Production, Run
from .tests import custom


class OperationTrialTests(TestCase):
    def setUp(self):
        owner = get_user_model().objects.create_user("test-trial")
        self.client.force_login(owner)
        self.project = Production.objects.create(owner=owner, name="Резка")
        cfg = custom()
        self.s = self.project.scenarios.create(name="База", config=cfg)
        self.base = self.s.runs.create(revision=1, snapshot=cfg, horizon=200, target=5,
                                      result=run_model(cfg, 200, 5))
        self.url = reverse("improve", args=[self.base.pk])
        self.fields = {"operation":"cut", "method":"Другой инструмент", "basis":"estimate", "seconds":"40"}

    def test_compare_and_save_single_technology_hypothesis(self):
        r = self.client.post(self.url, {**self.fields, "manual_action":"compare"})
        self.assertContains(r, "Условное время для проверки")
        self.assertEqual(r.context["rows"][0], ("Выпуск, шт.", 4, 5, 1))
        self.assertEqual(self.project.scenarios.count(), 1)
        self.assertEqual(Run.objects.count(), 1)
        r = self.client.post(self.url, {**self.fields, "manual_action":"save"}, follow=True)
        self.assertContains(r, "Другой инструмент")
        alt = Run.objects.exclude(pk=self.base.pk).get()
        for key in ("flows","resources","materials"):
            self.assertEqual(self.base.snapshot[key], alt.snapshot[key])
        self.assertEqual(alt.result["acceptance"], [40,80,120,160,200])
        self.assertEqual(alt.result["manual_change"]["basis"], "Условное время для проверки")
        self.assertTrue(alt.result["log"])
        self.assertContains(self.client.get(reverse("dashboard", args=[alt.pk])), "Условное время для проверки")
        self.s.refresh_from_db()
        self.assertEqual(self.s.config["nodes"][1]["seconds"],50)

    def test_validates_required_method_basis_and_operation(self):
        for fields in ({"operation":"out"}, {"method":""}, {"basis":""}, {"seconds":"0"}, {"seconds":"50"}):
            with self.subTest(fields=fields):
                r = self.client.post(self.url, {**self.fields, **fields, "manual_action":"compare"})
                self.assertContains(r, 'class="errorlist')
        self.assertEqual(Run.objects.count(),1)
