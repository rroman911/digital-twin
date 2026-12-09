from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .domain import run_model
from .fixtures import venio
from .models import Production, Run
from .monthly import month_form, month_values, monthly_comparison
from .optimize import analyze
from .tests import custom


class MonthlyCalculatorTests(SimpleTestCase):
    def setUp(self):
        self.base = dict(accepted=10, revenue=12000, cost=9000, profit=3000)
        self.alt = dict(accepted=12, revenue=14400, cost=9400, profit=5000)
        self.data = {"month_shifts":"20","month_staff":"7000","month_other":"3000,00",
                     "month_investment":"60000"}

    def estimate(self, **overrides):
        form = month_form({**self.data, **overrides}, comparison=True)
        return monthly_comparison(self.base, self.alt, month_values(form))

    def test_shift_cost_already_included_plus_increment_only(self):
        result = self.estimate()
        self.assertEqual(result["base"]["accepted"], 200)
        self.assertEqual(result["variant"]["accepted"], 240)
        self.assertEqual(result["variant"]["cost"], 188000)
        self.assertEqual(result["recurring"], 10000)
        self.assertEqual(result["total_variant_cost"], 198000)
        self.assertEqual(result["net_variant"], 90000)
        self.assertEqual(result["effect"], 30000)
        self.assertEqual(result["first_month"], -30000)
        self.assertEqual(result["payback"], Decimal("2.00"))

    def test_no_payback_for_zero_investment_or_nonpositive_effect(self):
        self.assertIsNone(self.estimate(month_investment="0")["payback"])
        self.assertIsNone(self.estimate(month_staff="37000")["payback"])
        self.assertIsNone(self.estimate(month_staff="57000")["payback"])

    def test_form_validates_shift_and_amount_bounds(self):
        for kwargs in ({"month_shifts":"0"}, {"month_shifts":"94"},
                       {"month_staff":"-100"}, {"month_other":"NaN"},
                       {"month_investment":"100.111"}):
            with self.subTest(kwargs=kwargs):
                self.assertIsNone(month_values(month_form({**self.data, **kwargs}, comparison=True)))


class MonthlyWalkthroughTests(TestCase):
    def setUp(self):
        owner = get_user_model().objects.create_user("test-month")
        self.client.force_login(owner)
        self.project = Production.objects.create(owner=owner, name="Месячный прогноз")
        cfg = custom()
        self.s = self.project.scenarios.create(name="База", config=cfg)
        self.base = self.s.runs.create(revision=1, snapshot=cfg, horizon=200, target=5,
                                      result=run_model(cfg, 200, 5))
        self.improve_url = reverse("improve", args=[self.base.pk])
        self.fields = {"operation":"cut", "method":"Другой инструмент", "basis":"estimate", "seconds":"40"}
        self.month = {"month_shifts":"20", "month_staff":"100,50", "month_other":"20",
                      "month_investment":"8000"}

    def test_dashboard_projects_existing_result_without_new_run(self):
        r = self.client.get(reverse("dashboard", args=[self.base.pk]), {"month_shifts":19})
        self.assertContains(r, "Прогноз за месяц")
        self.assertEqual(r.context["month"]["accepted"],76)
        self.assertEqual(Run.objects.count(), 1)

    def test_manual_optimization_preview_and_saved_comparison_keep_assumptions(self):
        r = self.client.post(self.improve_url, {**self.fields, **self.month, "manual_action":"compare"})
        self.assertContains(r, "Экономика оптимизации за месяц")
        self.assertContains(r, "Разовые вложения")
        self.assertEqual(r.context["month"]["base"]["accepted"], 80)
        self.assertEqual(r.context["month"]["variant"]["accepted"], 100)
        self.assertEqual(r.context["month"]["recurring"], Decimal("120.50"))
        self.assertEqual(Run.objects.count(),1)
        preview = r.context["month"]
        r = self.client.post(self.improve_url, {**self.fields, **self.month, "manual_action":"save"}, follow=True)
        self.assertEqual(r.context["month"], preview)
        self.assertEqual(Run.objects.count(), 2)
        r = self.client.get(r.redirect_chain[0][0], {**r.wsgi_request.GET.dict(), **self.month, "month_shifts":"10"})
        self.assertEqual(r.context["month"]["variant"]["accepted"],50)

    def test_invalid_budget_cannot_be_saved(self):
        r = self.client.post(self.improve_url, {**self.fields, **self.month, "month_other":"-1",
                                               "manual_action":"save"})
        self.assertContains(r, 'class="errorlist')
        self.assertIsNone(r.context["month"])
        self.assertEqual(Run.objects.count(),1)

    def test_mismatched_shifts_do_not_display_financial_gain(self):
        cfg = self.base.snapshot
        alternate = self.s.runs.create(revision=1, snapshot=cfg, horizon=250, target=5,
                                       result=run_model(cfg, 250, 5))
        r = self.client.get(reverse("compare", args=[self.s.pk]), {"a":self.base.pk, "b":alternate.pk})
        self.assertContains(r, "Месячный эффект не рассчитан")
        self.assertIsNone(r.context["month"])

    def test_automatic_logistic_improvement_can_be_budgeted_and_saved(self):
        cfg = venio()
        horizon, target = 1400, 10
        baseresult = run_model(cfg,horizon,target)
        baseline = self.s.runs.create(revision=1, snapshot=cfg, horizon=horizon,target=target,result=baseresult)
        choice = analyze(cfg,horizon,target,baseresult,"output")["featured"][0]["choice"]
        path = reverse("improve",args=[baseline.pk])
        post = {"objective":"output",**self.month}
        preview = self.client.post(path,{**post,"compare_choice":choice})
        self.assertEqual(preview.context["month"]["variant"]["accepted"],40)
        self.assertEqual(preview.context["month"]["recurring"],Decimal("120.50"))
        saved = self.client.post(path,{**post,"choice":choice},follow=True)
        self.assertEqual(saved.context["month"],preview.context["month"])
