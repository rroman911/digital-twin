from copy import deepcopy

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .domain import run_model, validate
from .fixtures import venio, venio_coordinates
from .layout_search import move_effect
from .models import Production
from .optimize import analyze


def displaced_venio():
    c = venio_coordinates()
    next(n for n in c["nodes"] if n["id"] == "n8")["y"] = 270
    return c


def rm8_variant(report):
    return next(v for v in report["variants"] if v["layout_effect"]["name"].startswith("РМ8"))


class LayoutTrials(SimpleTestCase):
    def test_move_evaluates_same_horizon_without_changing_production(self):
        c = displaced_venio()
        snapshot = deepcopy(c)
        before = run_model(c,1800,10)
        report = analyze(c,1800,10,before,"layout")
        v = rm8_variant(report)
        after = run_model(v["config"],1800,10)
        self.assertEqual(c,snapshot)
        self.assertTrue(v["improves"])
        self.assertLessEqual(report["attempted"],12)
        self.assertLess(after["acceptance"][0],before["acceptance"][0])
        self.assertEqual((before["accepted"],after["accepted"]),(2,2))
        self.assertLess(v["layout_effect"]["after_m"],v["layout_effect"]["before_m"])
        self.assertLess(v["layout_effect"]["after_s"],v["layout_effect"]["before_s"])
        self.assertTrue(any(leg["loaded"] for leg in v["layout_effect"]["routes"]))
        self.assertTrue(any(not leg["loaded"] for leg in v["layout_effect"]["routes"]))
        for key in ("flows","materials","resources"):
            self.assertEqual(c[key],v["config"][key])
        self.assertEqual([x["seconds"] for x in c["nodes"] if "seconds" in x],
                         [x["seconds"] for x in v["config"]["nodes"] if "seconds" in x])
        self.assertEqual({field for _,_,field,_ in v["edits"]} - {"x","y"}, set())
        dormant=v["config"]["routes"]
        self.assertEqual([x["meters"] for x in dormant],[x["meters"] for x in c["routes"]])
        self.assertFalse(validate({**v["config"],"distance_mode":"manual"}))

    def test_manual_disabled_and_empty_runs_do_not_recommend_moving(self):
        for config,horizon,status in (
            (venio(),1800,"manual"),
            ({**venio_coordinates(),"spatial":False},1800,"disabled"),
            (venio_coordinates(),10,"no_routes"),
        ):
            with self.subTest(status=status):
                base = run_model(config,horizon,10)
                report=analyze(config,horizon,10,base,"layout")
                self.assertEqual(report["layout_status"],status)
                self.assertEqual(report["variants"],[])

    def test_fewer_deliveries_or_later_release_is_not_a_saving(self):
        c=displaced_venio()
        before=run_model(c,1800,10)
        v=rm8_variant(analyze(c,1800,10,before,"layout"))
        after=run_model(v["config"],1800,10)
        for key in ("trips","acceptance"):
            with self.subTest(key=key):
                bad=deepcopy(after)
                if key=="trips":
                    bad["flow_stats"]["f7_8"]["delivered"]-=1
                else:
                    bad["acceptance"][0]=before["acceptance"][0]+1
                self.assertIsNone(move_effect(v["config"],before,bad,v["edits"],*v["layout_move"]))


class LayoutPages(TestCase):
    def test_compare_and_save_apply_move_only_in_alternative(self):
        user=get_user_model().objects.create_user(username="layout")
        project=Production.objects.create(owner=user,name="Расстановка")
        c=displaced_venio()
        s=project.scenarios.create(name="База",config=c)
        before=run_model(c,1800,10)
        run=s.runs.create(revision=s.revision,snapshot=c,result=before,horizon=1800,target=10)
        self.client.force_login(user)
        path=reverse("improve",args=[run.pk])
        r=self.client.post(path,{"objective":"layout","layout_station":"n8"})
        self.assertContains(r,"Расстановка рабочих мест")
        self.assertContains(r,"Какой пост проверить")
        self.assertTrue(all(v["layout_effect"]["name"].startswith("РМ8") for v in r.context["report"]["variants"]))
        v=rm8_variant(r.context["report"])
        r=self.client.post(path,{"objective":"layout","layout_station":"n8","compare_choice":v["choice"]})
        self.assertContains(r,"Пробег на сопоставимых проходах")
        self.assertEqual(project.scenarios.count(),1)
        self.assertContains(r,'name="layout_station" value="n8"')
        r=self.client.post(path,{"objective":"layout","layout_station":"n8","choice":v["choice"]},follow=True)
        self.assertContains(r,"Перестановка рабочего места")
        s.refresh_from_db()
        self.assertEqual(s.config,c)
        alt=project.scenarios.exclude(pk=s.pk).get()
        self.assertEqual(alt.config["nodes"],v["config"]["nodes"])
        self.assertEqual(alt.runs.get().result["layout_change"]["base_run"],run.pk)
        self.assertContains(self.client.get(reverse("editor",args=[alt.pk])),"Установка болтов")
