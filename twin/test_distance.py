from copy import deepcopy
from django.test import SimpleTestCase
from .domain import run_model, validate
from .fixtures import venio, venio_coordinates
from .tests import tc64


class CoordinateDistanceTests(SimpleTestCase):
    def config(self, scale=1):
        c = tc64()
        c.update(distance_mode="coordinates", units_per_meter=scale)
        c["routes"] = []
        return c

    def test_move_node_changes_both_legs_and_acceptance(self):
        c = self.config()
        start = run_model(c, 90, 2)
        self.assertEqual((start["acceptance"], start["empty"], start["loaded"]), ([30, 54], 20, 26))
        n = next(n for n in c["nodes"] if n["id"] == "B")
        # From D=(26,5) to B=(38,21): sqrt(12²+16²)=20, not Manhattan 28.
        n.update(x=38, y=21)
        moved = run_model(c, 90, 2)
        self.assertEqual((moved["acceptance"], moved["empty"], moved["loaded"]), ([30, 74], 30, 36))
        self.assertEqual([(r["src"],r["dst"],r["loaded"],r["meters"]) for r in moved["routes"]],
                         [("S","A",False,10),("A","D",True,16),("D","B",False,20),("B","D",True,20)])
        self.assertEqual(moved["routes"][-1]["points"], [[38, 21], [26, 5]])

    def test_scale_applies_to_walk_but_not_loading_and_unloading(self):
        r = run_model(self.config(2), 90, 2)
        self.assertEqual((r["acceptance"],r["empty"],r["loaded"]), ([17,31], 10, 13))

    def test_existing_hand_config_keeps_its_detour_and_is_not_modified(self):
        c = tc64()
        snapshot = deepcopy(c)
        manual = run_model(c, 90, 2)
        self.assertEqual((manual["acceptance"],manual["loaded"]), ([34,58],30))
        c.update(distance_mode="coordinates",units_per_meter=1)
        self.assertEqual(run_model(c, 90, 2)["acceptance"],[30,54])
        self.assertEqual(c["routes"],snapshot["routes"])
        c["distance_mode"]="manual"
        self.assertEqual(run_model(c, 90, 2)["acceptance"],[34,58])

    def test_bad_scale_does_not_fall_back_silently(self):
        for v in (None, 0, True, 10001, "12", float("inf")):
            with self.subTest(v=v):
                self.assertTrue(any("масштаб" in e for e in validate(self.config(v))))

    def test_no_transport_keeps_its_fixed_delay(self):
        c = self.config()
        c["flows"][0].update(resource="",seconds=3)
        r = run_model(c, 90, 2)
        c["nodes"][1].update(x=500,y=500)
        self.assertEqual(run_model(c, 90, 2)["acceptance"],r["acceptance"])
        self.assertEqual(r["acceptance"][0],3)

    def test_distinct_nodes_can_share_the_same_coordinate(self):
        c = self.config()
        for n in c["nodes"]:
            n.update(x=0,y=0)
        r=run_model(c, 90, 2)
        self.assertEqual(r["acceptance"],[4,9])
        self.assertEqual((r["empty"],r["loaded"]),(0,0))

    def test_venio_rm8_changes_travel_and_acceptance_only_in_coordinate_mode(self):
        fixed, geometric = venio(), venio_coordinates()
        for config in (fixed, geometric):
            with self.subTest(mode=config.get("distance_mode", "manual")):
                horizon=1800 if config is geometric else 3000
                base=run_model(config, horizon, 10)
                config["nodes"][7]["y"]=270
                # The editor moves the endpoints, but not the entered meters.
                for route in config["routes"]:
                    if route["src"]=="n8":
                        route["points"][0]=[480,270]
                    if route["dst"]=="n8":
                        route["points"][-1]=[480,270]
                moved=run_model(config, horizon, 10)
                self.assertGreater(base["accepted"], 0)
                self.assertEqual(base["accepted"], moved["accepted"])
                self.assertEqual(base["trips"], moved["trips"])
                if config is geometric:
                    self.assertGreater(moved["loaded"], base["loaded"])
                    self.assertGreater(moved["empty"], base["empty"])
                    self.assertGreater(moved["acceptance"][0], base["acceptance"][0])
                else:
                    for metric in ("loaded","empty","acceptance"):
                        self.assertEqual(moved[metric],base[metric])
