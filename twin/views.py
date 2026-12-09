import json
from urllib.parse import urlencode
from copy import deepcopy
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.db.models import F
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_POST,require_GET
from .models import Production,Scenario,Run
from .domain import validation_issues,run_model,BadModel,Limit,ENGINE_VERSION
from .fixtures import PRESETS,blank
from .demo import enabled as demo_enabled, bounded_workspace, is_guest
from .analytics_visuals import visual_review
from .optimize import GOALS, analyze
from .strategy_forms import OperationTrial
from .monthly import (comparison_month_context, month_form, month_values,
                      monthly_shift_projection, stored_month_inputs)

def bounded(val,max_len=100):
    return (val or "").strip()[:max_len]
def get_p(request,pk):
    return get_object_or_404(Production,owner=request.user,pk=pk)
def get_s(request,pk):
    return get_object_or_404(Scenario,project__owner=request.user,pk=pk)
def get_r(request,pk):
    return get_object_or_404(Run,scenario__project__owner=request.user,pk=pk)
def shell(request,template,active,project=None,**ctx):
    return render(request,"twin/"+template,{"active":active,"p":project,"demo_guest":is_guest(request.user),**ctx})
def defaults(cfg):
    return cfg.get("default_horizon",3600),cfg.get("default_target",10)

def experiment_query(data):
    kept={}
    for key,cap in (("horizon",86400),("target",20000)):
        try:
            val=int(data.get(key,""))
        except (ValueError,TypeError):
            continue
        if 1<=val<=cap: kept[key]=val
    return kept

def scenario_url(name,pk,query):
    path=reverse(name,args=[pk])
    return path+"?"+urlencode(query) if query else path

@require_http_methods(["GET","POST"])
def register(request):
    if demo_enabled(): return redirect("demo")
    if request.user.is_authenticated: return redirect("index")
    form=UserCreationForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        login(request,form.save())
        return redirect("index")
    return shell(request,"login.html","",form=form,register=True)

@login_required
@require_GET
def index(request):
    return shell(request,"index.html","index",projects=Production.objects.filter(owner=request.user).order_by("-updated"),presets=PRESETS.keys())

@login_required
@require_POST
@transaction.atomic
def create(request):
    for kind in ("models","scenarios"):
        if (response:=bounded_workspace(request.user,kind)) is not None: return response
    preset=request.POST.get("preset")
    label,cfg,h,t=(PRESETS[preset][0],PRESETS[preset][1](),*PRESETS[preset][2:]) if preset in PRESETS else ("Новая модель",blank(),3600,10)
    name=bounded(request.POST.get("name")) or label
    p=Production.objects.create(owner=request.user,name=name)
    s=p.scenarios.create(name="Базовый сценарий",config={**cfg,"default_horizon":h,"default_target":t})
    return redirect("editor",s.pk)

@login_required
@require_POST
@transaction.atomic
def project_action(request,pk,action):
    p=get_p(request,pk)
    if action=="delete":
        p.delete(); return redirect("index")
    if action=="copy":
        for kind,n in (("models",1),("scenarios",p.scenarios.count())):
            if (response:=bounded_workspace(request.user,kind,n)) is not None: return response
        cloned=Production.objects.create(owner=request.user,name=("Копия · "+p.name)[:100])
        for s in p.scenarios.all(): cloned.scenarios.create(name=s.name,config=deepcopy(s.config))
        return redirect("editor",cloned.scenarios.first().pk)
    return HttpResponseBadRequest("Неизвестное действие.")

@login_required
@require_POST
def choose_project(request,pk):
    return redirect("editor",get_p(request,pk).scenarios.first().pk)

@login_required
@require_POST
def clone(request,pk):
    s=get_s(request,pk)
    if (response:=bounded_workspace(request.user,"scenarios")) is not None: return response
    v=s.project.scenarios.create(name=bounded(request.POST.get("name")) or f"Альтернатива {s.project.scenarios.count()}",config=deepcopy(s.config))
    return redirect("editor",v.pk)

@login_required
@require_http_methods(["GET","POST"])
def editor(request,pk):
    s=get_s(request,pk); issues=[]; note=""; cfg=s.config
    params=experiment_query(request.GET)
    recheck=request.GET.get("repair")=="1"
    if recheck and request.method=="GET":
        issues=validation_issues(cfg)
    if request.method=="POST":
        cmd=request.POST.get("cmd")
        try:
            proposed=json.loads(request.POST["config"],parse_constant=lambda _: float("nan"))
            if not isinstance(proposed,dict) or any(not isinstance(proposed.get(k,[]),list) or any(not isinstance(x,dict) for x in proposed.get(k,[])) for k in ("nodes","flows","materials","resources","routes")): raise ValueError
            json.dumps(proposed,allow_nan=False)
            cfg=proposed
        except (ValueError,TypeError,KeyError):
            issues=[{"message":"Не удалось прочитать конфигурацию."}]
        if not issues:
            if cmd=="check":
                issues=validation_issues(cfg)
                if not issues: note="Проверка пройдена. Конфигурация готова к расчёту."
            elif cmd=="save":
                try: revision=int(request.POST.get("revision"))
                except (TypeError,ValueError): return HttpResponseBadRequest("Не передана редакция.")
                if Scenario.objects.filter(pk=s.pk,revision=revision).update(config=cfg,revision=F("revision")+1,name=bounded(request.POST.get("scenario_name")) or s.name):
                    Production.objects.filter(pk=s.project_id).update(name=bounded(request.POST.get("project_name")) or s.project.name,updated=timezone.now())
                    return redirect(scenario_url("editor",s.pk,params))
                issues=[{"message":"Сценарий изменён в другой вкладке. Откройте свежую редакцию перед сохранением."}]
    repairable=[item for item in issues if item.get("tab")]
    try: focus=repairable[int(request.GET.get("issue",0))] if repairable else None
    except (ValueError,IndexError): focus=repairable[0]
    return shell(request,"editor.html","editor",s.project,s=s,config=cfg,issues=issues,focus=focus,note=note,
                 simulation_url=scenario_url("simulation",s.pk,params))

@login_required
@require_http_methods(["GET","POST"])
def simulation(request,pk):
    s=get_s(request,pk); cfg=s.config; issues=validation_issues(cfg); errs=[]; h,t=defaults(cfg)
    params=experiment_query(request.POST if request.method=="POST" else request.GET)
    h=params.get("horizon",h); t=params.get("target",t)
    repairs=[(item["message"],scenario_url("editor",s.pk,{**params,"repair":1,"issue":index}))
             for index,item in enumerate(item for item in issues if item.get("tab"))]
    errs=[item["message"] for item in issues if not item.get("tab")]
    if request.method=="POST":
        if repairs:
            return redirect(repairs[0][1])
        if (response:=bounded_workspace(request.user,"runs")) is not None: return response
        try:
            h=int(request.POST.get("horizon","")); t=int(request.POST.get("target",""))
            result=run_model(cfg,h,t)
        except (BadModel,Limit,ValueError) as e:
            errs=str(e).splitlines() if isinstance(e,(BadModel,Limit)) else ["Горизонт и план должны быть целыми числами."]
        else:
            row=s.runs.create(revision=s.revision,snapshot=deepcopy(cfg),horizon=h,target=t,result=result)
            return redirect("dashboard",row.pk)
    return shell(request,"simulation.html","simulation",s.project,s=s,errors=errs,repairs=repairs,horizon=h,target=t,
                 runs=Run.objects.filter(scenario__project=s.project).select_related("scenario").order_by("-pk")[:35])

@login_required
@require_GET
def dashboard(request,pk):
    row=get_r(request,pk); result=row.result; old=row.revision!=row.scenario.revision
    names={n["id"]:n["name"] for n in row.snapshot["nodes"]}
    flows=[(f'{names[f["src"]]} → {names[f["dst"]]}',result["flow_stats"][f["id"]])
           for f in row.snapshot["flows"] if f["id"] in result.get("flow_stats",{})]
    projection_form=month_form(request.GET)
    inputs=month_values(projection_form)
    projection=monthly_shift_projection(result,inputs["month_shifts"]) if inputs else None
    return shell(request,"dashboard.html","dashboard",row.scenario.project,s=row.scenario,run=row,r=result,old=old,
                 outdated=result.get("engine")!=ENGINE_VERSION,
                 visual=visual_review(row.snapshot,result,row.horizon),flows=flows,
                 month_form=projection_form,month=projection,month_inputs=inputs)


@login_required
@require_POST
def rerun(request,pk):
    row=get_r(request,pk)
    if (response:=bounded_workspace(request.user,"runs")) is not None: return response
    try: result=run_model(row.snapshot,row.horizon,row.target)
    except (BadModel,Limit) as ex: return HttpResponseBadRequest(str(ex),content_type="text/plain; charset=utf-8")
    new=row.scenario.runs.create(revision=row.revision,snapshot=deepcopy(row.snapshot),horizon=row.horizon,target=row.target,result=result)
    return redirect("dashboard",new.pk)

@login_required
@require_GET
def latest(request,pk):
    s=get_s(request,pk)
    row=Run.objects.filter(scenario__project=s.project).order_by("-pk").first()
    return redirect("dashboard",row.pk) if row else redirect("simulation",s.pk)

METRICS=[("accepted","Выпуск, шт."),("plan","Выполнение плана, %"),("rate","Производительность, шт./ч"),
         ("vpp","Среднее ВПП, с"),("rejected","Брак, ед."),("trips","Доставки"),("loaded","Гружёный пробег, м"),
         ("empty","Пустой пробег, м"),("wait","Ожидание заявки, с"),("wip_value","Стоимость НЗП, ₽"),
         ("cost","Затраты, ₽"),("unit","Себестоимость, ₽"),("profit","Прибыль, ₽")]

def comparison_rows(base_result, alternate_result):
    rows=[]
    for k,name in METRICS:
        x,y=base_result.get(k),alternate_result.get(k)
        rows.append((name,x,y,round(y-x,2) if x is not None and y is not None else None))
    return rows

def save_alternative(base, label, config, result, month_inputs=None):
    if month_inputs is not None:
        result["monthly_assumptions"]={"base_run":base.pk, "fields":stored_month_inputs(month_inputs)}
    s=base.scenario
    for kind in ("scenarios","runs"):
        if (response:=bounded_workspace(s.project.owner,kind)) is not None: return response
    with transaction.atomic():
        alt=s.project.scenarios.create(name=label[:100],config=config)
        alt_run=alt.runs.create(revision=alt.revision,snapshot=deepcopy(config),
                                horizon=base.horizon,target=base.target,result=result)
    return redirect(scenario_url("compare",s.pk,{"a":base.pk,"b":alt_run.pk}))

@login_required
@require_GET
def compare(request,pk):
    s=get_s(request,pk); runs=Run.objects.filter(scenario__project=s.project).select_related("scenario").order_by("-pk")
    a,b=None,None
    for key in ("a","b"):
        value=request.GET.get(key)
        if value and value.isdigit() and 0<int(value)<2**63:
            row=get_object_or_404(runs,pk=int(value))
            if key=="a": a=row
            else: b=row
    rows=comparison_rows(a.result,b.result) if a and b else []
    comparable=not(a and b and (a.horizon!=b.horizon or a.target!=b.target))
    mixed_engine=bool(a and b and a.result.get("engine")!=b.result.get("engine"))
    monthly={}
    if a and b:
        stored=b.result.get("monthly_assumptions") or {}
        saved=stored.get("fields") if stored.get("base_run")==a.pk else None
        monthly=comparison_month_context(request.GET,a.result,b.result,saved=saved,
                                         allowed=comparable and not mixed_engine)
    return shell(request,"compare.html","compare",s.project,s=s,runs=runs[:100],a=a,b=b,rows=rows,
                 comparable=comparable,mixed_engine=mixed_engine,**monthly)

@login_required
@require_http_methods(["GET","POST"])
def improve(request,pk):
    base=get_r(request,pk); s=base.scenario
    if base.result.get("engine")!=ENGINE_VERSION: return redirect("dashboard",base.pk)
    report=None
    objective=request.POST.get("objective") or request.GET.get("objective") or "output"
    if objective not in GOALS:
        objective="output"
    layout_stations={n["id"]:n["name"] for n in base.snapshot["nodes"]
                     if n["kind"] in ("operation","quality")}
    layout_station=(request.POST.get("layout_station") or request.GET.get("layout_station") or "") if objective=="layout" else ""
    if layout_station not in layout_stations:
        layout_station=""
    raw_cost=""
    no_new_staff=False
    errors=[]
    manual_action=request.POST.get("manual_action") if request.method=="POST" else None
    trial=OperationTrial(base.snapshot["nodes"],request.POST if manual_action else None)
    if manual_action:
        if manual_action not in {"compare","save"}:
            return HttpResponseBadRequest("Неизвестное действие.")
        if trial.is_valid():
            data=trial.cleaned_data
            config=deepcopy(base.snapshot)
            node=next(n for n in config["nodes"] if n["id"]==data["operation"])
            before=node["seconds"]
            node["seconds"]=data["seconds"]
            config.update(default_horizon=base.horizon,default_target=base.target)
            label=f'{node["name"]}: {before} → {data["seconds"]} с'
            try:
                complete=run_model(config,base.horizon,base.target,include_log=manual_action=="save")
            except (BadModel,Limit) as ex:
                trial.add_error(None,str(ex))
            else:
                proof={"label":label,"method":data["method"],"basis":dict(trial.fields["basis"].choices)[data["basis"]]}
                monthly=comparison_month_context(request.POST,base.result,complete)
                inputs=month_values(monthly["month_form"])
                if manual_action=="compare" or inputs is None:
                    return shell(request,"compare.html","compare",s.project,s=s,a=base,preview=proof,trial=trial,
                                 rows=comparison_rows(base.result,complete),objective=objective,comparable=True,**monthly)
                complete["manual_change"]=proof
                return save_alternative(base,label,config,complete,
                                        inputs if monthly["month_form"].is_bound else None)
    elif request.method=="POST":
        raw_cost=request.POST.get("extra_cost","").strip()[:40]
        no_new_staff=request.POST.get("no_new_staff")=="1"
        try:
            extra_cost=float(raw_cost.replace(",", ".")) if raw_cost else None
            if extra_cost is not None and not 0<=extra_cost<=1e12:
                raise ValueError
        except ValueError:
            errors=["Лимит дополнительных затрат должен быть неотрицательным числом до 1 трлн ₽."]
        if not errors:
            try:
                report=analyze(base.snapshot,base.horizon,base.target,base.result,objective,
                               no_new_staff=no_new_staff,extra_cost=extra_cost,layout_station=layout_station)
            except (BadModel,Limit) as ex:
                errors=[str(ex)]
        compare_choice=request.POST.get("compare_choice")
        choice=compare_choice if compare_choice is not None else request.POST.get("choice")
        if report and choice is not None:
            try:
                i=int(choice)-1
                if i<0: raise ValueError
                cand=report["variants"][i]
            except (ValueError,IndexError):
                return HttpResponseBadRequest("Выберите вариант из списка.")
            config=deepcopy(cand["config"])
            config.update(default_horizon=base.horizon,default_target=base.target)
            # The search retains only a compact summary. A saved run must contain
            # the full event journal, geometry and other dashboard data.
            try:
                complete=run_model(config,base.horizon,base.target,include_log=compare_choice is None)
            except (BadModel,Limit) as ex:
                return HttpResponseBadRequest(str(ex),content_type="text/plain; charset=utf-8")
            if cand.get("layout_effect"):
                complete["layout_change"]={**cand["layout_effect"],"base_run":base.pk}
            monthly=comparison_month_context(request.POST,base.result,complete)
            inputs=month_values(monthly["month_form"])
            if compare_choice is not None or inputs is None:
                return shell(request,"compare.html","compare",s.project,s=s,a=base,preview=cand,
                             rows=comparison_rows(base.result,complete),objective=objective,
                             goal=GOALS[objective],raw_cost=raw_cost,no_new_staff=no_new_staff,layout_station=layout_station,
                             comparable=True,mixed_engine=False,**monthly)
            return save_alternative(base,cand["label"],config,complete,
                                    inputs if monthly["month_form"].is_bound else None)
    return shell(request,"improve.html","compare",s.project,s=s,run=base,goals=GOALS,goal=GOALS[objective],
                 objective=objective,report=report,layout_stations=layout_stations,layout_station=layout_station,raw_cost=raw_cost,no_new_staff=no_new_staff,errors=errors,trial=trial)
