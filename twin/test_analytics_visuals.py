from copy import deepcopy

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .analytics_visuals import station_signal, visual_review
from .domain import run_model
from .fixtures import venio
from .models import Production
from .tests import custom, tc64


class VisualDiagnosticsTests(SimpleTestCase):
    def test_utilization_alone_does_not_flag_possible_bottleneck(self):
        self.assertEqual(station_signal({"util": 100, "queue": 0.1}, 100)[0], "")
        self.assertEqual(station_signal({"util": 89, "queue": 10}, 100)[0], "")
        self.assertEqual(station_signal({"util": 90, "queue": 1}, 100)[0], "limit")

    def test_output_buffer_waits_separate_from_running_bottleneck_or_starvation(self):
        self.assertEqual(station_signal({"util": 5, "queue": 10, "blocked": {"Выходной буфер заполнен": 20}}, 100)[0], "wait")
        self.assertEqual(station_signal({"util": 5, "queue": 10, "blocked": {"Нет входных материалов": 95}}, 100)[0], "")

    def test_bottleneck_signal_preserves_saved_coordinates(self):
        snapshot = custom()
        result = run_model(snapshot, 200, 5)
        visual = visual_review(snapshot, result, 200)
        self.assertEqual([(n["name"], n["x"], n["y"], n["status"]) for n in visual["nodes"] if n["status"]],
                         [("Резка", 230, 80, "limit")])

    def test_manual_spaghetti_keeps_detour_and_metrics_reconcile(self):
        snapshot = tc64()
        result = run_model(snapshot, 60, 2)
        map_ = visual_review(snapshot, result, 60)["spaghetti"]
        self.assertEqual((map_["empty"]["count"], map_["empty"]["total"]), (2, 20))
        self.assertEqual((map_["loaded"]["count"], map_["loaded"]["total"]), (2, 30))
        self.assertEqual(map_["empty_share"], 40)
        route = next(p for p in map_["paths"] if p["src"] == "A")
        self.assertEqual((route["points"], route["dst"], route["total"], route["workers"]),
                         ("10,5 10,3 26,3 26,5", "D", 20, "Логист №1"))
        self.assertTrue(route["arrow"])

    def test_spaghetti_reconstructs_order_and_keeps_parallel_logists_distinct(self):
        snapshot = tc64()
        snapshot["resources"][0]["qty"] = 2
        result = run_model(snapshot, 90, 2)
        trace = visual_review(snapshot, result, 90)["spaghetti"]["trace"]
        self.assertEqual(trace["workers"], ["Логист №1", "Логист №2"])
        legs = [(trace["routes"][route], worker, time) for route, worker, time in trace["legs"]]
        self.assertEqual(legs, [
            (["Старт", "A", False, 10], 0, 10),
            (["A", "D", True, 20], 0, 32),
            (["Старт", "B", False, 36], 1, 41),
            (["B", "D", True, 10], 1, 53),
        ])

    def test_metric_scale_only_for_coordinates_and_uses_same_drawing_units(self):
        snapshot = tc64()
        manual = visual_review(snapshot, run_model(snapshot, 90, 2), 90)["spaghetti"]
        self.assertIsNone(manual["scale_bar"])
        snapshot.update(distance_mode="coordinates", units_per_meter=0.25)
        coordinates = visual_review(snapshot, run_model(snapshot, 90, 2), 90)["spaghetti"]
        self.assertEqual(coordinates["scale_bar"], {"meters": "200", "width": 50})

    def test_spaghetti_keeps_same_endpoints_and_distance_after_node_moves_only_in_new_run(self):
        snapshot = tc64()
        snapshot.update(distance_mode="coordinates", units_per_meter=1)
        original = deepcopy(snapshot)
        result = run_model(original, 90, 2)
        snapshot["nodes"][2].update(x=38, y=21)
        moved = visual_review(snapshot, run_model(snapshot, 90, 2), 90)
        history = visual_review(original, result, 90)
        moved_path = next(p for p in moved["spaghetti"]["paths"] if p["src"] == "B")
        old_path = next(p for p in history["spaghetti"]["paths"] if p["src"] == "B")
        self.assertEqual((moved_path["points"], moved_path["total"]), ("38,21 26,5", 20))
        self.assertEqual((old_path["points"], old_path["total"]), ("26,15 26,5", 10))

    def test_complete_walk_counts_when_delivery_still_unloading(self):
        snapshot = tc64()
        result = run_model(snapshot, 33, 2)
        self.assertEqual(result["trips"], 0)
        map_ = visual_review(snapshot, result, 33)["spaghetti"]
        self.assertEqual((map_["empty"]["count"], map_["loaded"]["count"]), (1, 1))

    def test_grouped_passages_keep_counts_and_total_even_when_journal_is_disabled(self):
        snapshot = venio()
        result = run_model(snapshot, 1200, 10, include_log=False)
        map_ = visual_review(snapshot, result, 1200)["spaghetti"]
        self.assertFalse(result["log"])
        self.assertTrue(map_["paths"])
        self.assertTrue(any(p["passages"] > 1 for p in map_["rows"]))
        self.assertEqual(sum(p["passages"] for p in map_["rows"]), len(result["routes"]))
        self.assertEqual(map_["empty"]["total"], result["empty"])
        self.assertEqual(map_["loaded"]["total"], result["loaded"])

    def test_venio_map_marks_waiting_transport_flows_not_unrequested_late_flows(self):
        snapshot = venio()
        result = run_model(snapshot, 1200, 10)
        visual = visual_review(snapshot, result, 1200)
        self.assertEqual(len(visual["transport_alerts"]), 3)
        chosen = [f["title"] for f in visual["transport_alerts"]]
        self.assertTrue(any("РМ1" in f and "РМ2" in f for f in chosen))
        self.assertFalse(any("РМ9" in f for f in chosen))
        self.assertEqual(len([e for e in visual["layout"]["edges"] if e["wait"]]), 3)
        nodes = {n["index"]: n for n in visual["nodes"]}
        for alert in visual["transport_alerts"]:
            origin = nodes[alert["index"]]
            self.assertEqual(origin["id"], alert["src"])
            self.assertIn(origin["status"], ("limit", "wait", "transport"))
            self.assertTrue(origin["explanation"])


    def test_manual_detour_expands_both_maps_to_same_frame(self):
        snapshot = tc64()
        snapshot["routes"][2]["points"][1] = [1000, 800]
        result = run_model(snapshot, 90, 2)
        visual = visual_review(snapshot, result, 90)
        for k, expected in (("width", 1160), ("height", 875)):
            self.assertEqual(visual["layout"][k], expected)
            self.assertEqual(visual["spaghetti"][k], expected)

    def test_spaghetti_is_unavailable_when_only_fixed_delay_is_simulated(self):
        snapshot = tc64()
        snapshot["spatial"] = False
        result = run_model(snapshot, 90, 2)
        self.assertFalse(visual_review(snapshot, result, 90)["spaghetti"]["available"])

    def test_zero_distance_leg_is_in_table_but_has_no_visible_arrow(self):
        snapshot = tc64()
        snapshot.update(distance_mode="coordinates", units_per_meter=1)
        for node in snapshot["nodes"]:
            node.update(x=0, y=0)
        map_ = visual_review(snapshot, run_model(snapshot, 90, 2), 90)["spaghetti"]
        self.assertFalse(map_["paths"])
        self.assertEqual(sum(p["passages"] for p in map_["rows"]), 4)
        self.assertIsNone(map_["empty_share"])


class VisualDashboardTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="map-tester")
        self.client.force_login(user)
        self.production = Production.objects.create(owner=user, name="Тест")

    def get_dashboard(self, cfg):
        s = self.production.scenarios.create(name="Испытание", config=cfg)
        r = s.runs.create(revision=s.revision, snapshot=cfg, horizon=200, target=5,
                          result=run_model(cfg, 200, 5))
        return self.client.get(reverse("dashboard", args=[r.pk]))

    def test_dashboard_exposes_colour_and_text_for_possible_bottleneck(self):
        response = self.get_dashboard(custom())
        self.assertContains(response, 'analysis-node node-limit" transform="translate(230,80)"')
        self.assertContains(response, 'Возможное узкое место')
        self.assertContains(response, 'Пост занят 100% смены')
        self.assertContains(response, 'Показать на карте ↑')
        self.assertContains(response, 'не участвовало в расчёте перевозок')

    def test_dashboard_exposes_route_directions_and_legend(self):
        response = self.get_dashboard(tc64())
        self.assertContains(response, 'points="10,5 10,3 26,3 26,5"')
        self.assertContains(response, 'leg-loaded')
        self.assertContains(response, 'leg-empty')
        self.assertContains(response, 'A → D')
        self.assertContains(response, 'Логист №1')
        self.assertContains(response, 'Это не замер в цехе.')
        self.assertContains(response, 'Линии построены по точкам')
        self.assertContains(response, 'Пройти маршрут по шагам')
        self.assertNotContains(response, 'class="spaghetti-scale"')

    def test_dashboard_marks_waiting_transport_arrows_and_explains_the_signal(self):
        response = self.get_dashboard(venio())
        self.assertContains(response, 'analysis-flow transport-wait')
        self.assertContains(response, 'Ожидание логиста')
        self.assertContains(response, 'node-transport')
        self.assertContains(response, 'Ждёт логиста')
