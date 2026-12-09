import json

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .domain import BadModel, run_model, validation_issues
from .fixtures import link, material
from .models import Production, Run
from .tests import custom


def quality_config(**rule):
    cfg=custom()
    cfg["nodes"][1].update(kind="quality",**rule)
    return cfg


class QualityRateTests(SimpleTestCase):
    def test_quality_percentage_reduces_only_good_output_and_preserves_input_cost(self):
        baseline=run_model(quality_config(reject_pct=0),250,5)
        self.assertEqual((baseline["accepted"],baseline["rejected"],baseline["cost"]),(5,0,250))
        for rate,good,bad,expected_times in [
            (0,5,0,[50,100,150,200,250]),
            (25,4,1,[50,100,150,250]),
            (37.5,4,1,[50,100,200,250]),
            (100,0,5,[]),
        ]:
            with self.subTest(rate=rate):
                cfg=quality_config(reject_pct=rate)
                result=run_model(cfg,250,5)
                self.assertEqual(result,run_model(cfg,250,5))
                self.assertEqual((result["accepted"],result["rejected"],result["made"]),(good,bad,5))
                self.assertEqual((result["acceptance"],result["cost"]),(expected_times,250))
                self.assertEqual(result["revenue"],good*300)
                self.assertEqual(result["quality"],[{"id":"cut","name":"Резка","checked":5,"good":good,
                    "rejected":bad,"rate":100*bad/5,"configured_rate":rate,"legacy_every":0}])

    def test_partial_batch_keeps_only_good_units_and_allocates_material_cost(self):
        cfg=quality_config(reject_pct=30)
        cfg["nodes"][0]["stock"]["sheet"]=10
        cfg["nodes"][1].update(inputs={"sheet":5},outputs={"part":5})
        result=run_model(cfg,100,10)
        self.assertEqual((result["accepted"],result["rejected"],result["cost"]),(7,3,360))
        self.assertEqual(result["acceptance"],[50]*4+[100]*3)
        self.assertEqual(result["quality"][0]["rate"],30)

    def test_mixed_output_does_not_always_reject_one_kind(self):
        cfg=quality_config(reject_pct=50)
        cfg["materials"].append(material("scrim","Ткань"))
        cfg["nodes"][1]["outputs"]["scrim"]=1
        cfg["nodes"][2]["inputs"]["scrim"]=1
        cfg["flows"].append(link("cloth","cut","out","scrim"))
        result=run_model(cfg,250,5)
        self.assertEqual((result["acceptance"],result["rejected"]),([50,150,250],4))

    def test_old_period_is_preserved_and_zero_percent_overrides_it(self):
        old=run_model(quality_config(reject=2),200,5)
        self.assertEqual((old["accepted"],old["rejected"]),(2,2))
        self.assertEqual(old["quality"][0]["legacy_every"],2)
        new=run_model(quality_config(reject=2,reject_pct=0),200,5)
        self.assertEqual((new["accepted"],new["rejected"]),(4,0))

    def test_invalid_rate_points_to_quality_node_and_blocks_run(self):
        for value in [-1,100.001,"30",True,None,float("inf")]:
            with self.subTest(value=value):
                cfg=quality_config(reject_pct=value)
                issue=validation_issues(cfg)[0]
                self.assertEqual((issue["tab"],issue["collection"],issue["uid"],issue["field"]),
                                 ("graph","nodes","cut","reject_pct"))
                with self.assertRaises(BadModel):
                    run_model(cfg,200,5)

    def test_no_completed_inspection_yet(self):
        row=run_model(quality_config(reject_pct=20),10,5)["quality"][0]
        self.assertEqual((row["checked"],row["good"],row["rejected"],row["rate"]),(0,0,0,None))


class QualityRateWebTest(TestCase):
    def test_editor_save_and_simulate_percentage(self):
        u=get_user_model().objects.create_user(username="qc_user")
        self.client.force_login(u)
        p=Production.objects.create(owner=u,name="Линия с ОТК")
        s=p.scenarios.create(name="База",config=quality_config())
        cfg=quality_config(reject_pct=40)
        response=self.client.post(reverse("editor",args=[s.pk]),
            {"cmd":"save","config":json.dumps(cfg),"revision":s.revision,"project_name":p.name,"scenario_name":s.name})
        self.assertEqual(response.status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.config["nodes"][1]["reject_pct"],40)
        result=self.client.post(reverse("simulation",args=[s.pk]),{"horizon":250,"target":5},follow=True)
        self.assertContains(result,"Контроль качества за смену")
        self.assertContains(result,"Списано")
        self.assertContains(result,"40%")
        run=Run.objects.get()
        self.assertEqual((run.result["accepted"],run.result["rejected"]),(3,2))
        self.assertEqual(run.snapshot["nodes"][1]["reject_pct"],40)
