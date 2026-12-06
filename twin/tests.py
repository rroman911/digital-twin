import json
from copy import deepcopy
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .domain import validate,run_model,BadModel
from .fixtures import blank,node,link,material,packaging,venio
from .models import Production,Scenario,Run
from .optimize import candidates

def custom():
    cfg=blank()
    cfg.update(price=300,fixed=100)
    cfg["materials"]=[material("sheet","Лист",25),material("part","Панель")]
    cfg["nodes"]=[node("in","Сырьё","source",80,80,stock={"sheet":5}),
                  node("cut","Резка","operation",230,80,seconds=50,inputs={"sheet":1},outputs={"part":1},uses={"saw":1}),
                  node("out","Приёмка","sink",390,80,inputs={"part":1})]
    cfg["flows"]=[link("f1","in","cut","sheet"),link("f2","cut","out","part")]
    cfg["resources"]=[{"id":"saw","name":"Станок","kind":"machine","qty":1,"rate":360}]
    return cfg

def tc64():
    cfg=blank()
    cfg["materials"]=[material("m","Деталь"),material("b","Заготовка")]
    cfg["nodes"]=[node("S","Старт","buffer",0,5),node("A","A","source",10,5,stock={"m":1}),
                  node("B","B","operation",26,15,seconds=5,stock={"b":1},inputs={"b":1},outputs={"m":1}),
                  node("D","D","sink",26,5,inputs={"m":1})]
    cfg["flows"]=[link("ad","A","D","m",1,"r"),link("bd","B","D","m",1,"r")]
    cfg["resources"]=[{"id":"r","name":"Логист","kind":"transport","qty":1,"rate":0,"start":"S","speed":1,"load":2,"unload":2}]
    coords={n["id"]:[n["x"],n["y"]] for n in cfg["nodes"]}
    cfg["routes"]=[dict(id=a+b,src=a,dst=b,meters=d,points=[coords[a],coords[b]]) for a,b,d in [
        ("S","A",10),("S","B",36),("A","D",20),("B","D",10),("D","A",16),("D","B",10)]]
    cfg["routes"][2]["points"]=[[10,5],[10,3],[26,3],[26,5]]
    cfg["spatial"]=True
    return cfg

class EngineTests(TestCase):
    def test_given_packaging_oracle_and_boundary(self):
        r=run_model(packaging(),270,5)
        self.assertEqual(r["acceptance"],[90,135,180,225,270])
        self.assertEqual((r["vpp"],r["accepted"]),(150,5))
        self.assertFalse(any(x["kind"]=="Операция начата" and x["t"]==270 for x in r["log"]))
    def test_custom_material_flow_cost_and_determinism(self):
        cfg=custom()
        a=run_model(cfg,200,5)
        self.assertEqual(a["acceptance"],[50,100,150,200])
        self.assertEqual(a["accepted"],4)
        self.assertEqual(a["cost"],220)
        self.assertEqual(a,run_model(cfg,200,5))
        cfg["nodes"][1]["seconds"]=40
        self.assertEqual(run_model(cfg,200,5)["accepted"],5)
    def test_validation_rejects_cycles_bad_material_and_disconnected_operation(self):
        cfg=custom()
        cfg["flows"].append(link("rev","cut","in","part"))
        self.assertTrue(any("цикл" in x for x in validate(cfg)))
        cfg=custom(); cfg["nodes"][1]["inputs"]={"unknown":1}
        self.assertTrue(validate(cfg))
        cfg=custom(); del cfg["flows"][1]
        self.assertTrue(validate(cfg))
    def test_shared_machine_and_parallel_merge(self):
        cfg=blank()
        cfg["materials"]=[material(i,i) for i in ("raw","a","b","out")]
        cfg["resources"]=[{"id":"m","name":"Станок","kind":"machine","qty":1,"rate":0}]
        cfg["nodes"]=[node("a","A","operation",20,20,seconds=30,stock={"raw":1},inputs={"raw":1},outputs={"a":1},uses={"m":1}),
                      node("b","B","operation",40,40,seconds=50,stock={"raw":1},inputs={"raw":1},outputs={"b":1},uses={"m":1}),
                      node("c","C","operation",60,20,seconds=20,inputs={"a":1,"b":1},outputs={"out":1}),
                      node("d","D","sink",80,20,inputs={"out":1})]
        cfg["flows"]=[link("1","a","c","a"),link("2","b","c","b"),link("3","c","d","out")]
        self.assertEqual(run_model(cfg,100,1)["acceptance"],[100])
        cfg["resources"][0]["qty"]=2
        self.assertEqual(run_model(cfg,100,1)["acceptance"],[70])
    def test_quality_rejects_one_batch(self):
        cfg=custom(); cfg["nodes"][1].update(kind="quality",reject=2)
        r=run_model(cfg,200,5)
        self.assertEqual((r["accepted"],r["rejected"],r["made"]),(2,2,4))
    def test_TC64_position_and_metrics(self):
        cfg=tc64()
        for d,times,wait,total in [(20,[34,58],14.5,30),(16,[30,54],12.5,26)]:
            cfg["routes"][2]["meters"]=d
            if d==16: cfg["routes"][2]["points"]=[[10,5],[26,5]]
            r=run_model(cfg,60,2)
            self.assertEqual((r["acceptance"],r["empty"],r["loaded"],r["wait"]),(times,20,total,wait))
            self.assertIn("из D:",[x["detail"].split(" №1, ")[-1][:5] for x in r["log"] if x["kind"]=="Логист назначен"])
    def test_optimize_leaves_configured_operation_duration_unchanged(self):
        cfg=custom(); base=run_model(cfg,200,5)
        self.assertEqual(base["accepted"],4)
        alt=candidates(cfg,200,5,base,"output")
        self.assertFalse(any(v["improves"] for v in alt))
        self.assertEqual(cfg["nodes"][1]["seconds"],50)
    def test_venio_editable_example(self):
        cfg=venio()
        self.assertEqual(validate(cfg),[])
        self.assertGreater(run_model(cfg,1800,10)["trips"],0)

class WebTests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.u=U.objects.create_user(username="engineer",password="testpassword#123")
        self.v=U.objects.create_user(username="other",password="testpassword#456")
        self.client.force_login(self.u)
    def create(self):
        self.assertEqual(self.client.post(reverse("create"),{"name":"Новая линия"}).status_code,302)
        return Scenario.objects.get(project__owner=self.u)
    def save(self,s,cfg):
        url=reverse("editor",args=[s.pk])
        r=self.client.post(url,{"cmd":"save","config":json.dumps(cfg),"revision":s.revision,
                            "project_name":"Новая линия","scenario_name":"База"},follow=True)
        s.refresh_from_db()
        self.assertContains(r,"Конструктор")
    def test_blank_to_report_to_alternative(self):
        s=self.create()
        self.assertEqual(s.config["nodes"],[])
        self.save(s,custom())
        r=self.client.post(reverse("simulation",args=[s.pk]),{"horizon":200,"target":5},follow=True)
        self.assertContains(r,"К полному журналу")
        run=Run.objects.get(); self.assertEqual(run.result["accepted"],4)
        s.refresh_from_db()
        self.assertEqual(s.config["nodes"][1]["seconds"],50)
        self.assertEqual(run.snapshot["nodes"][1]["seconds"],50)

    def test_compare_variant_without_implicit_save_then_save_both(self):
        s=self.create()
        cfg=venio()
        run=s.runs.create(revision=s.revision,snapshot=cfg,horizon=1200,target=10,
                          result=run_model(cfg,1200,10))
        url=reverse("improve",args=[run.pk])
        r=self.client.post(url,{"objective":"output","compare_choice":"1"})
        self.assertContains(r,"Сравнение с базовым сценарием")
        self.assertContains(r,"Вариант пока не сохранён")
        self.assertEqual(r.context["rows"][0],("Выпуск, шт.",0,1,1))
        self.assertEqual(s.project.scenarios.count(),1)
        self.assertEqual(Run.objects.count(),1)
        r=self.client.post(url,{"objective":"output","choice":"1"},follow=True)
        self.assertContains(r,"Сравнение сценариев")
        self.assertContains(r,"Открыть настройки альтернативы")
        run2=Run.objects.exclude(pk=run.pk).get()
        base_times={n["id"]:n.get("seconds") for n in cfg["nodes"]}
        alt_times={n["id"]:n.get("seconds") for n in run2.snapshot["nodes"]}
        self.assertEqual(base_times,alt_times)
        self.assertEqual((run2.horizon,run2.target,run2.result["accepted"]),(1200,10,1))
        self.assertEqual(run2.result["acceptance"],[1141.91])
        self.assertTrue(run2.result["log"])
        self.assertContains(self.client.get(reverse("dashboard",args=[run2.pk])),"К полному журналу")
        self.assertEqual(r.context["a"].pk,run.pk)
        self.assertEqual(r.context["b"].pk,run2.pk)
        self.assertEqual(self.client.post(url,{"compare_choice":"0"}).status_code,400)
        self.client.force_login(self.v)
        self.assertEqual(self.client.post(url,{"compare_choice":"1"}).status_code,404)

    def test_model_and_run_access_is_private(self):
        s=self.create(); self.save(s,custom())
        self.client.post(reverse("simulation",args=[s.pk]),{"horizon":200,"target":5})
        row=Run.objects.get()
        self.client.force_login(self.v)
        for url in [reverse("dashboard",args=[row.pk]),reverse("editor",args=[s.pk]),reverse("simulation",args=[s.pk]),reverse("improve",args=[row.pk])]:
            self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(reverse("project_action",args=[s.project_id,"delete"])).status_code,404)
        self.assertEqual(Production.objects.count(),1)
    def test_no_saved_run_on_validation_error(self):
        s=self.create()
        r=self.client.post(reverse("simulation",args=[s.pk]),{"horizon":200,"target":5},follow=True)
        self.assertContains(r,"Добавьте узлы процесса")
        self.assertFalse(Run.objects.exists())
    def test_logout_requires_login_again(self):
        self.assertEqual(self.client.post(reverse("logout")).status_code,302)
        self.assertRedirects(self.client.get("/"),"/login/?next=/")

class RegressionTests(TestCase):
    def test_exact_horizon_with_two_buffers(self):
        c=custom()
        c["flows"].pop()
        c["nodes"].extend([node("x","Буфер 1","buffer",300,40),node("y","Буфер 2","buffer",330,70)])
        # Reverse link order forces the scheduler to visit the graph again at T.
        c["flows"] += [link("end","y","out","part"),link("mid","x","y","part"),link("start","cut","x","part")]
        r=run_model(c,200,5)
        self.assertEqual(r["acceptance"],[50,100,150,200])
        self.assertFalse(any(x["kind"]=="Операция начата" and x["t"]==200 for x in r["log"]))

    def test_full_fifo_wait_and_no_room_at_horizon(self):
        c=custom()
        c["flows"][0]["resource"]="truck"; c["flows"][0]["seconds"]=10
        c["resources"].append({"id":"truck","name":"Логист","kind":"transport","qty":1,"rate":0})
        r=run_model(c,50,5)
        self.assertEqual(r["trips"],5)
        self.assertEqual(r["wait"],20)
        self.assertEqual([x["t"] for x in r["log"] if x["kind"]=="Логист назначен"],[0,10,20,30,40])
        r=run_model(c,40,5)
        self.assertEqual((r["trips"],r["pending"],r["wait"]),(4,1,15))

    def test_input_and_output_cannot_exceed_local_capacity(self):
        c=custom(); c["nodes"][1]["capacity"]=1
        c["nodes"][1]["inputs"]["sheet"]=2
        self.assertTrue(any("полный набор входов" in s for s in validate(c)))
        c["nodes"][1]["inputs"]["sheet"]=1; c["nodes"][1]["outputs"]["part"]=2
        self.assertTrue(any("полный выход" in s for s in validate(c)))

    def test_optimizer_includes_transport_despite_resource_order(self):
        c=venio(); base=run_model(c,1800,10)
        values=candidates(c,1800,10,base,"output")
        self.assertEqual([(x["label"],x["result"]["accepted"]) for x in values if x["label"]=="Логист: 1 → 2 ед."],[("Логист: 1 → 2 ед.",4)])

    def test_venio_combined_variant_original_horizon(self):
        c=venio(); orig=run_model(c,1200,10)
        self.assertEqual(orig["accepted"],0)
        c["resources"][-1]["qty"]=2
        for f in c["flows"]:
            if f["id"] in {"f8_9","f9_10"}: f["items"]={k:1 for k in f["items"]}
        improved=run_model(c,1200,10)
        self.assertEqual(improved["acceptance"],[1141.91])
        c["nodes"][7]["seconds"]=120
        self.assertEqual(run_model(c,1200,10)["acceptance"],[1071.74,1172.57])

    def test_seeded_linear_cases_against_independent_tandem_oracle(self):
        from random import Random
        rnd=Random(26893)
        for case in range(120):
            count=rnd.randint(1,8); widths=[rnd.randint(1,35) for _ in range(rnd.randint(1,5))]
            previous=[0]*(count+1)
            for duration in widths:
                current=[0]
                for i in range(1,count+1): current.append(max(previous[i],current[-1])+duration)
                previous=current
            T=rnd.choice(previous[1:]) if case%2==0 else rnd.randint(1,previous[-1]+20)
            c=blank()
            c["materials"]=[material(f"m{i}",f"m{i}") for i in range(len(widths)+1)]
            c["nodes"]=[node("s","Склад","source",10,40,stock={"m0":count})]
            for i,sec in enumerate(widths,1):
                c["nodes"].append(node(f"n{i}",f"Пост {i}","operation",10+i*130,40,seconds=sec,inputs={f"m{i-1}":1},outputs={f"m{i}":1}))
            c["nodes"].append(node("b","Буфер","buffer",900,40))
            c["nodes"].append(node("t","Приёмка","sink",1020,40,inputs={f"m{len(widths)}":1}))
            for i,(first,last) in enumerate(zip(c["nodes"],c["nodes"][1:])):
                c["flows"].append(link(f"f{i}",first["id"],last["id"],f"m{min(i,len(widths))}"))
            with self.subTest(case=case):
                actual=run_model(c,T,count)
                self.assertEqual(actual["acceptance"],[x for x in previous[1:] if x<=T])

class LegacyRunTests(TestCase):
    def test_old_result_is_not_overwritten_on_snapshot_rerun(self):
        user=get_user_model().objects.create_user(username="legacy")
        p=Production.objects.create(owner=user,name="Old")
        s=p.scenarios.create(name="Old",config=custom(),revision=3)
        data=run_model(custom(),200,5); data.pop("engine")
        data["accepted"]=3
        old=s.runs.create(snapshot=custom(),result=data,horizon=200,target=5,revision=1)
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("dashboard",args=[old.pk])),"старой версией")
        r=self.client.post(reverse("rerun",args=[old.pk]),follow=True)
        self.assertContains(r,"4 / 5")
        new=s.runs.exclude(pk=old.pk).get()
        old.refresh_from_db()
        self.assertEqual((new.revision,new.result["engine"],old.result["accepted"]),(1,"0.3",3))
        self.assertContains(self.client.get(reverse("compare",args=[s.pk]),{"a":old.pk,"b":new.pk}),"разными версиями движка")


class OptimizerDiagnosticsTests(TestCase):
    def test_same_line_different_goals_choose_different_changes(self):
        from .optimize import analyze
        cfg=custom()
        cfg["price"]=25
        cfg["resources"][0]["qty"]=2
        base=run_model(cfg,200,5)
        self.assertEqual((base["accepted"],base["profit"],base["vpp"]),(4,-140,50))
        output=analyze(cfg,200,5,base,"output")
        profit=analyze(cfg,200,5,base,"profit")["featured"][0]
        time=analyze(cfg,200,5,base,"time")
        self.assertFalse(output["featured"])
        self.assertEqual(output["operation_checks"][0]["seconds"],50)
        self.assertEqual((profit["label"],profit["result"]["profit"]),("Станок: 2 → 1 ед.",-120))
        self.assertFalse(time["featured"])
        self.assertEqual((cfg["nodes"][1]["seconds"],cfg["resources"][0]["qty"]),(50,2))

    def test_venio_multistep_search_and_constraints(self):
        from .optimize import analyze
        cfg=venio(); base=run_model(cfg,1200,10)
        r=analyze(cfg,1200,10,base,"output")
        best=r["featured"][0]
        self.assertEqual((best["result"]["accepted"],best["first"],best["result"]["wait"]),(1,1141.91,11.28))
        self.assertEqual(best["controls"],[("Только дополнительный ресурс",0,None),("Только изменение партий",0,None)])
        self.assertTrue(all(v["config"]["nodes"][7]["seconds"]==171 for v in r["variants"]))
        self.assertTrue(all(not v["improves"] for v in r["variants"] if len(v["edits"])==1))
        self.assertEqual(analyze(cfg,1200,10,base,"output",no_new_staff=True)["positive"],0)
        self.assertEqual(analyze(cfg,1200,10,base,"output",extra_cost=0)["positive"],0)
        self.assertTrue(analyze(cfg,1200,10,base,"time")["not_rankable"])

    def test_flow_counters_and_old_snapshot(self):
        from .optimize import analyze
        cfg=tc64()
        base=run_model(cfg,28,2)
        for f in base["flow_stats"].values():
            self.assertEqual(f["requested"],f["assigned"]+f["pending"])
            self.assertEqual(f["assigned"],f["active"]+f["delivered"])
        self.assertEqual(base["flow_stats"]["ad"]["active"],1)
        self.assertEqual(base["flow_stats"]["bd"]["pending"],1)
        cfg=custom(); before=run_model(cfg,200,5)
        old={k:v for k,v in before.items() if k not in ("flow_stats","vpp_count","acceptance_vpp")}
        self.assertEqual(analyze(cfg,200,5,old,"output")["base"]["accepted"],4)
        self.assertNotIn("flow_stats",old)

    def test_mixed_transport_batch_is_never_changed_out_of_proportion(self):
        cfg=custom()
        cfg["materials"].append(material("other","Прокладка"))
        cfg["nodes"][0]["stock"].update(sheet=10,other=5)
        cfg["nodes"][1]["inputs"]={"sheet":2,"other":1}
        cfg["resources"].append(dict(id="log",name="Логист",kind="transport",qty=1,rate=0))
        cfg["flows"][0].update(items={"sheet":4,"other":2},resource="log",seconds=5)
        base=run_model(cfg,200,5)
        variants=candidates(cfg,200,5,base,"output")
        batch=[v for v in variants if v["family"]=="batch"]
        self.assertEqual([x["config"]["flows"][0]["items"] for x in batch],[{"sheet":2,"other":1}])

    def test_empty_batch_error_names_the_flow(self):
        cfg=custom();cfg["flows"][1]["items"]={}
        self.assertIn("Поток «Резка → Приёмка»: задайте состав партии (материал и количество).",validate(cfg))


class RepairNavigationTests(TestCase):
    setUp=WebTests.setUp
    create=WebTests.create
    save=WebTests.save
    def test_bad_flows_show_individual_targets_and_preserve_experiment(self):
        s=self.create()
        cfg=custom()
        cfg["flows"][0]["items"]={}
        cfg["flows"][1]["items"]={}
        self.save(s,cfg)
        r=self.client.post(reverse("simulation",args=[s.pk]),{"horizon":200,"target":5},follow=True)
        self.assertContains(r,"Резка → Приёмка")
        self.assertIn("horizon=200",r.redirect_chain[0][0])
        self.assertContains(r,"К симуляции")
        self.assertEqual([(i["tab"],i["uid"],i["field"]) for i in r.context["issues"]],
                         [("flows","f1","items"),("flows","f2","items")])
        self.assertEqual(r.context["focus"]["uid"],"f1")
        self.assertFalse(Run.objects.exists())
        path=reverse("editor",args=[s.pk])
        r=self.client.get(path,{"repair":"1","issue":"1"})
        self.assertEqual(r.context["focus"]["uid"],"f2")
        cfg["flows"][0]["items"]={"sheet":1}
        cfg["flows"][1]["items"]={"part":1}
        cfg["nodes"][-1]["inputs"]={}
        self.save(s,cfg)
        s.refresh_from_db()
        r=self.client.post(path,{"cmd":"check","config":json.dumps(cfg),"revision":s.revision})
        self.assertEqual((r.context["focus"]["collection"],r.context["focus"]["uid"],r.context["focus"]["field"]),
                         ("nodes","out","inputs"))
