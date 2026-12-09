import json
from copy import deepcopy

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .analytics_visuals import visual_review
from .domain import run_model, validation_issues
from .fixtures import venio
from .models import Production
from .tests import custom


class CycleDiagnosticsTests(SimpleTestCase):
    def station(self, cfg, node, horizon=1200, target=10):
        review = visual_review(cfg, run_model(cfg, horizon, target), horizon)
        return next(station for station in review["stations"] if station["id"] == node)

    def test_long_venio_cycle_is_not_presented_as_proven_excess(self):
        station = self.station(venio(), "n8")
        self.assertEqual(station["status"], "long-cycle")
        self.assertEqual(station["done"], 0)
        self.assertIn("171 с/цикл", station["explanation"])
        self.assertIn("102 с/цикл", station["explanation"])
        self.assertIn("Норматив не задан", station["explanation"])
        self.assertIn("ни один цикл не завершён", station["explanation"])

    def test_over_norm_cycle_does_not_depend_on_work_starting_or_change_engine_output(self):
        base = venio()
        cfg = deepcopy(base)
        cfg["nodes"][7]["norm_seconds"] = 150.5
        station = self.station(cfg, "n8")
        self.assertEqual(station["status"], "over-norm")
        self.assertIn("171 с/цикл при норме 150,5 с/цикл", station["explanation"])
        self.assertIn("20,5 с дольше (+13,6%)", station["explanation"])
        self.assertEqual(run_model(base, 1200, 10), run_model(cfg, 1200, 10))

    def test_configured_norm_at_or_above_cycle_avoids_cycle_diagnostic(self):
        cfg = venio()
        for norm in (171, 190):
            cfg["nodes"][7]["norm_seconds"] = norm
            self.assertFalse(any(s["status"] in {"over-norm", "long-cycle"}
                                 for s in self.station(cfg, "n8")["signals"]))

    def test_explicit_norm_does_not_hide_existing_queue_signal(self):
        cfg = custom()
        cfg["nodes"][1]["norm_seconds"] = 40
        station = self.station(cfg, "cut", 200, 5)
        self.assertEqual(station["status"], "limit")
        self.assertEqual([s["status"] for s in station["signals"]], ["limit", "over-norm"])

    def test_longest_screen_excludes_multi_unit_operations(self):
        cfg = venio()
        cfg["nodes"][7]["outputs"]["m8"] = 2
        review = visual_review(cfg, run_model(cfg, 1200, 10), 1200)
        self.assertFalse(any(p["status"] == "long-cycle" for p in review["stations"]))

    def test_validation_scopes_invalid_norm_to_its_post(self):
        for invalid in (0, -3, 86401, None, "20", True):
            with self.subTest(invalid=invalid):
                cfg = custom()
                cfg["nodes"][1]["norm_seconds"] = invalid
                self.assertEqual([(i["tab"], i["uid"], i["field"]) for i in validation_issues(cfg)],
                                 [("graph", "cut", "norm_seconds")])


class CycleDiagnosticsEditorTests(TestCase):
    def test_editor_save_and_simulation_show_norm_on_map_without_changing_old_run(self):
        user = get_user_model().objects.create_user(username="norm-tester")
        self.client.force_login(user)
        cfg = venio()
        project = Production.objects.create(owner=user, name="Тест норматива")
        scenario = project.scenarios.create(name="Сценарий", config=cfg)
        launch = reverse("simulation", args=[scenario.pk])
        old = self.client.post(launch, {"horizon": 1200, "target": 10}, follow=True)
        self.assertContains(old, "analysis-node node-long-cycle")
        cfg["nodes"][7]["norm_seconds"] = 150
        edit = reverse("editor", args=[scenario.pk])
        self.assertEqual(self.client.post(edit, {"cmd": "save", "revision": scenario.revision, "config": json.dumps(cfg)}).status_code, 302)
        scenario.refresh_from_db()
        self.assertEqual(scenario.config["nodes"][7]["norm_seconds"], 150)
        new = self.client.post(launch, {"horizon": 1200, "target": 10}, follow=True)
        self.assertContains(new, "analysis-node node-over-norm")
        self.assertContains(new, "171 с/цикл при норме 150 с/цикл")
        previous = self.client.get(old.redirect_chain[-1][0])
        self.assertContains(previous, "analysis-node node-long-cycle")
        self.assertNotContains(previous, "analysis-node node-over-norm")
