from django.test import SimpleTestCase
from .domain import run_model
from .fixtures import venio
from .tests import tc64
from .optimize import analyze


class TacticalStrategyTests(SimpleTestCase):
    def test_interventions_match_transport_delays_but_never_retime_operations(self):
        config=venio()
        horizon=1200
        baseline=run_model(config,horizon,10)
        report=analyze(config,horizon,10,baseline,"output")
        for v in report["variants"]:
            self.assertFalse(any(k=="nodes" and field=="seconds" for k,_,field,_ in v["edits"]))
            if v["family"]!="combo":
                continue
            index=next(i for k,i,field,_ in v["edits"] if k=="resources" and field=="qty")
            pool=config["resources"][index]["id"]
            flows=[config["flows"][i] for k,i,field,_ in v["edits"] if k=="flows" and field=="items"]
            self.assertTrue(all(f["resource"]==pool for f in flows))
            if len(flows)==2:
                self.assertEqual(flows[0]["dst"],flows[1]["src"])
            self.assertIn("Длительность операций не меняется",v["basis"])
        best=report["featured"][0]
        experiments=[run_model(best["config"],horizon,10,include_log=False)]
        self.assertEqual(experiments[0]["acceptance"],[1141.91])
        self.assertEqual(experiments[0]["accepted"],best["result"]["accepted"])
        self.assertEqual(best["controls"],[("Только дополнительный ресурс",0,None),("Только изменение партий",0,None)])

    def test_incomplete_delivery_without_wait_does_not_imply_more_staff_needed(self):
        cfg=tc64()
        result=run_model(cfg,1,1)
        self.assertEqual(result["flow_stats"]["ad"]["active"],1)
        self.assertEqual(result["flow_stats"]["ad"]["wait"],0)
        report=analyze(cfg,1,1,result,"output")
        self.assertFalse(any(v["family"]=="staff" for v in report["variants"]))

    def test_redundant_combination_is_not_recommended_when_single_measure_is_as_good(self):
        config=venio()
        horizon=1400
        baseline=run_model(config,horizon,10)
        report=analyze(config,horizon,10,baseline,"output")
        redundant=[v for v in report["variants"] if v.get("no_extra_effect")]
        self.assertTrue(redundant)
        self.assertEqual(report["featured"][0]["family"],"staff")
        for v in redundant:
            self.assertEqual(v["result"]["accepted"],2)
            self.assertFalse(v["improves"])
            self.assertNotIn(v,report["featured"])
