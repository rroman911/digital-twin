"""Reproducible, bounded what-if search driven by a baseline simulation."""
from collections import Counter
from copy import deepcopy
from functools import reduce
from math import gcd

from .domain import BadModel, Limit, run_model
from .layout_search import align_manual_route_ends, move_effect, suggest_moves

GOALS = {
    "output": {"name": "Больше выпуска", "rule": "Больше принятых изделий за то же время. Если два улучшения дают один выпуск, выше ставится более прибыльное."},
    "profit": {"name": "Выше прибыль", "rule": "Выше прибыль по заданным ценам и затратам. Варианты с потерей выпуска вынесены отдельно."},
    "layout": {"name": "Короче путь логиста", "rule": "Ищем перестановку одного рабочего места. Пробег должен сократиться на одних и тех же пройденных участках, а доставок и готовых изделий не должно стать меньше."},
    "time": {"name": "Короче время прохождения", "rule": "Меньше среднее время прохождения по одинаковому числу первых приёмок, без потери выпуска."},
}
# Actual counterfactuals, not claims about what can be done in a factory.
METRICS = (
    ("accepted", "Принято, шт."), ("profit", "Прибыль, ₽"), ("vpp", "Среднее ВПП, с"),
    ("cost", "Затраты, ₽"), ("revenue", "Выручка, ₽"), ("rejected", "Брак, ед."),
    ("wait", "Ожидание назначения логиста, с"), ("trips", "Рейсы"),
    ("empty", "Пробег без груза, м"), ("loaded", "Пробег с грузом, м"),
    ("wip_value", "Стоимость НЗП, ₽"),
)
FAMILIES = {
    "staff": "Количество ресурсов",
    "batch": "Партия перевозки", "buffer": "Вместимость", "stock": "Стартовый запас",
    "combo": "Сочетание изменений",
    "layout": "Расстановка рабочих мест",
}
BUDGET = 60


def _delta(new, old):
    return round(new-old, 2) if new is not None and old is not None else None


def analyze(config, horizon, target, saved, objective, *, no_new_staff=False, extra_cost=None, layout_station=None):
    objective = objective if objective in GOALS else "output"
    # Historical v0.3 snapshots lack the structured diagnostic fields. Recompute
    # without storing a run; this does not change the original simulation.
    base = saved if "flow_stats" in saved and "acceptance_vpp" in saved else run_model(config, horizon, target, include_log=False)
    nodes = {n["id"]:n for n in config["nodes"]}
    sta = {s["id"]:s for s in base["station"]}
    ri = {r["id"]:i for i,r in enumerate(config["resources"])}
    hops = {n["id"]:0 for n in nodes.values() if n["kind"]=="sink"}
    for d in range(1,len(nodes)+1):
        next_hops={f["src"]:d for f in config["flows"]
                   if f["src"] not in hops and hops.get(f["dst"])==d-1}
        if not next_hops:
            break
        hops.update(next_hops)
    critical=set(hops)

    def execution_round(v):
        return run_model(v, horizon, target, include_log=False,
                         max_events=min(100000,max(5000,3*base["events"])))
    def score(r, matched=None, layout=None):
        if objective=="layout": return ((layout or {}).get("saving_s", 0), (layout or {}).get("saving", 0), r["accepted"],r["profit"])
        if objective=="profit": return (r["profit"],r["accepted"])
        if objective=="time": return (matched is not None, -(matched or 0),r["accepted"],r["profit"])
        return (r["accepted"],r["profit"])
    def primary(r, matched, layout):
        if objective=="layout": return layout is not None
        if objective=="time":
            return matched is not None and matched<0
        col = "accepted" if objective=="output" else "profit"
        return r[col]>base[col]

    seen = set(); specs = []; findings = []
    transport_edits = []; batch_edits = []; rows = []
    def candidate(family, edits, label, evidence, basis, practical):
        if objective=="layout" and family!="layout":
            return
        for k,pos,field,val in edits:
            if config[k][pos].get(field)==val:
                return
        key = tuple(sorted((k,pos,field,repr(val)) for k,pos,field,val in edits))
        if key in seen:
            return
        seen.add(key)
        specs.append(dict(family=family, edits=edits, label=label, evidence=evidence, basis=basis, practical=practical))

    st_rank = sorted(((i,n,sta[n["id"]]) for i,n in enumerate(config["nodes"]) if n["id"] in sta and n["id"] in critical),
                     key=lambda a:(a[2]["queue"]>0,a[2]["queue"],a[2]["util"],a[1]["seconds"]),reverse=True)
    # Observed operation durations are inputs, not decisions. A shorter
    # duration requires a real method and a measured or explicit assumed time.
    # Do not silently substitute a planning ratio or mix it with logistics.
    operation_checks=[]
    for _,n,st in st_rank:
        if not st["util"] or not st["peak"]:
            continue
        operation_checks.append(dict(name=n["name"], seconds=n["seconds"],
                                     peak=st["peak"], queue=st["queue"], util=st["util"]))
        if len(operation_checks)==3:
            break

    stat_r = {r["id"]:r for r in base["resource"]}
    fs = base["flow_stats"]
    transport_pressure = Counter()
    for f in config["flows"]:
        if f["id"] in fs:
            q=fs[f["id"]]
            transport_pressure[f["resource"]]+=q["wait_total"]+q["pending"]*horizon
    for rid,i in ri.items():
        r=config["resources"][i]; obs=stat_r[rid]
        qty=r["qty"]; is_transport=r["kind"]=="transport"
        pressure=transport_pressure[rid] if is_transport else obs["blocked"]
        if pressure>0 and qty<50:
            edits=[("resources",i,"qty",qty+1)]
            linked=[fs[f["id"]] for f in config["flows"] if f.get("resource")==rid and f["id"] in fs]
            pending=sum(q["pending"] for q in linked)
            total_wait=round(sum(q["wait_total"] for q in linked),2)
            assigned=sum(q["assigned"] for q in linked)
            msg=(f"Заявки к ресурсу «{r['name']}»: среднее ожидание назначения {round(total_wait/assigned,2)} с; без назначения к концу: {pending}."
                 if is_transport and assigned else
                 f"Заявки к ресурсу «{r['name']}» не были назначены к концу расчёта: {pending}."
                 if is_transport else f"Посты ждали этот ресурс {obs['blocked']} посто-секунд; загрузка ресурса {obs['util']}%.")
            candidate("staff",edits,f"{r['name']}: {qty} → {qty+1} ед.",msg,
                      "Добавить одну единицу, чтобы раньше назначать перевозки." if is_transport else "Добавить одну единицу, чтобы сократить ожидание свободного ресурса. Длительность самой операции остаётся прежней.",
                      "Ставка ресурса начисляется на всю смену. Проверьте стоимость и доступность дополнительной единицы.")
            if is_transport:
                transport_edits.append((pressure,edits,r["name"],msg))
        if objective=="profit" and qty>1 and r.get("rate",0)>0 and obs["util"]*qty <= 100*(qty-1):
            required=max((n.get("uses",{}).get(rid,0) for n in nodes.values()),default=0)
            if qty-1>=required:
                candidate("staff",[("resources",i,"qty",qty-1)],f"{r['name']}: {qty} → {qty-1} ед.",
                          f"Пул использован на {obs['util']}%; полный расчёт проверит, не возникнет ли очередь без одной единицы.",
                          f"При неизменном выпуске модельная экономия за смену: {round(r['rate']*horizon/3600,2)} ₽.",
                          "Проверьте сменные графики и минимальное число работников.")

    transport_flows=[]
    for i,f in enumerate(config["flows"]):
        q=fs.get(f["id"])
        if not q or f["dst"] not in critical:
            continue
        a,b=nodes[f["src"]],nodes[f["dst"]]
        label=f"из «{a['name']}» в «{b['name']}»"
        why=(f"Осталось {q['partial']} ед. груза: до полной партии не хватило материала."
             if q["partial"] else
             f"Заявок: {q['requested']}; доставок: {q['delivered']}; без назначения или в работе к концу: {q['pending']+q['active']}."
             if q["requested"] else "В базовом прогоне до этой перевозки не дошло ни одной полной партии.")
        # Late links stay eligible even if earlier delays prevented any request.
        prioritize=(-hops[b["id"]],int(q["partial"]>0),int(q["active"]>0),q["wait_total"])
        mul=reduce(gcd,f["items"].values()); entry=(prioritize,f["resource"],i,f,mul,label,why)
        transport_flows.append(entry)
        if mul>1:
            batch_edits.append(entry)
    batch_edits.sort(reverse=True,key=lambda x:x[0])
    for _,rid,i,f,mul,label,why in batch_edits[:8]:
        if not any(fs[f["id"]][k] for k in ("requested","partial")):
            continue
        for factor in sorted({1,*[x for x in range(mul//2,1,-1) if mul%x==0][:1]}):
            small={k:v//mul*factor for k,v in f["items"].items()}
            candidate("batch",[("flows",i,"items",small)],f"Уменьшить партию {label}",
                      why,f"Изменить размер партии с {sum(f['items'].values())} до {sum(small.values())} ед. Можно начать передачу раньше; пропорции материалов сохранены.",
                      "Сверьте допустимый размер партии. Меньшая партия может означать больше рейсов и пустого пробега.")

    for i,n,st in st_rank[:6]:
        cap=n.get("capacity",0); blocked=st["blocked"].get("Выходной буфер заполнен",0)
        if not cap or not blocked:
            continue
        capacity=cap+sum(n["outputs"].values())
        if capacity<=50000:
            candidate("buffer",[("nodes",i,"capacity",capacity)],f"{n['name']}: вместимость {cap} → {capacity} ед.",
                      f"Пост простаивал {blocked} с из-за заполненного места под выход.",
                      "Добавляем место на один выходной цикл и проверяем, исчезнет ли блокировка.",
                      "Проверьте фактическое свободное место и запас в процессе.")

    for i,n in enumerate(config["nodes"]):
        if n["kind"]!="source" or n.get("refill") or n["id"] not in critical or base["accepted"]>=target:
            continue
        original=n.get("stock",{})
        outgoing=[f for f in config["flows"] if f["src"]==n["id"]]
        eligible=[]
        for m,num in original.items():
            direct=[f for f in outgoing if m in f["items"]]
            if num>0 and len(direct)==1 and not base["stocks"].get(n["id"],{}).get(m):
                f=direct[0]; dest=sta.get(f["dst"],{}); starve=dest.get("blocked",{}).get("Нет входных материалов",0)
                if dest and starve>0 and m in nodes[f["dst"]].get("inputs",{}):
                    v = num+f["items"][m]
                    updated = {**original,m:v}
                    if v<=5000 and (not n.get("capacity") or sum(updated.values())<=n["capacity"]):
                        eligible.append((m,num,v,updated,starve))
        for m,num,v,updated,starve in eligible[:1]:
            name=next((x.get("name",m) for x in config["materials"] if x["id"]==m),m)
            candidate("stock",[("nodes",i,"stock",updated)],f"{n['name']} · {name}: запас {num} → {v}",
                      f"Источник исчерпал этот материал; следующий пост ждал входы {starve} с. Возможны и другие причины нехватки.",
                      "Добавляем одну передаваемую партию и проверяем влияние на выпуск.",
                      "Проверьте доступность материала и стоимость лишнего запаса.")

    layout_status, moves = suggest_moves(config,base,layout_station if objective=="layout" else None)
    for _,_,i,edits,old,new,n_passes in moves:
        name=config["nodes"][i]["name"]
        candidate("layout",edits,f"Переместить «{name}»",
                  f"В базовом прогоне логист прошёл {n_passes} участков от или до этого рабочего места (с грузом и без него).",
                  f"Координаты ({old[0]:g}; {old[1]:g}) → ({new[0]:g}; {new[1]:g}). Длительность операций, размеры партий и число логистов не меняются.",
                  "Модель считает прямые расстояния. Проверьте проходы, габариты, безопасность, коммуникации и стоимость переноса. Это проверенный моделью вариант, а не готовый проект перестановки.")
        specs[-1]["layout_move"]=(old,new)

    if objective=="time":
        family_order=("batch","staff","buffer","stock","combo")
    elif objective=="profit":
        family_order=("staff","buffer","stock","batch","combo")
    elif objective=="layout":
        family_order=("layout",)
    else:
        family_order=("staff","batch","buffer","stock","combo")
    if objective!="layout":
        family_order+=("layout",)
    complexity_budget=min(BUDGET,max(7,300000//max(base["events"],1)))
    def run_specs(seq, quota):
        attempted=0; skipped=0
        for spec in seq[:quota]:
            cfg=deepcopy(config)
            for k,i,field,val in spec["edits"]:
                cfg[k][i][field]=deepcopy(val)
            if spec["family"]=="layout":
                align_manual_route_ends(cfg,spec["edits"][0][1])
            attempted+=1
            try:
                r=execution_round(cfg)
            except (BadModel,Limit):
                skipped+=1
                continue
            layout_effect=None
            if spec["family"]=="layout":
                layout_effect=move_effect(cfg,base,r,spec["edits"],*spec["layout_move"])
                if layout_effect is None:
                    # Do not advertise/sell a shorter path that skipped work.
                    continue
            exclude=[]
            if no_new_staff and any(k=="resources" and val>config[k][i]["qty"] for k,i,field,val in spec["edits"]):
                exclude.append("Требуется увеличить количество ресурсов")
            additional=_delta(r["cost"],base["cost"])
            if extra_cost is not None and additional>extra_cost:
                exclude.append("Превышен лимит дополнительных затрат")
            matched_pairs=[(a,b) for a,b in zip(base["acceptance_vpp"],r["acceptance_vpp"]) if a is not None and b is not None]
            matched=tuple(round(sum(s)/len(s),2) for s in zip(*matched_pairs)) if matched_pairs else None
            matched_delta=_delta(matched[1],matched[0]) if matched else None
            improves=not exclude and primary(r,matched_delta,layout_effect) and (objective=="output" or r["accepted"]>=base["accepted"])
            tradeoff=not exclude and primary(r,matched_delta,layout_effect) and not improves
            values=[(description,base.get(k),r.get(k),_delta(r.get(k),base.get(k))) for k,description in METRICS]
            # Compare the same number of first accepted items separately from
            # the full-shift average, which may have a different sample size.
            count=min(base["accepted"],r["accepted"])
            cut=(base["acceptance"][count-1],r["acceptance"][count-1]) if count else None
            effects=[]
            for b in sorted(base["station"],key=lambda x:x["queue"],reverse=True):
                x=next((a for a in r["station"] if a["id"]==b["id"]),None)
                if x and (abs(x["queue"]-b["queue"])>=.1 or abs(x["idle"]-b["idle"])>=1):
                    effects.append((b["name"],b["queue"],x["queue"],b["idle"],x["idle"]))
                if len(effects)==3:
                    break
            rows.append({**spec,"result":{k:r.get(k) for k,_ in METRICS},"config":cfg,
                         "delta":{k:_delta(r.get(k),base.get(k)) for k,_ in METRICS},
                         "seen_flows":{k for k,q in r["flow_stats"].items() if q["requested"] or q["partial"]} if spec["family"]=="staff" else set(),
                         "layout_effect":layout_effect,"improves":improves,"tradeoff":tradeoff,"exclude":exclude,"values":values,"same_count":count,"cut":cut,
                         "matched":matched,"matched_n":len(matched_pairs),"matched_delta":matched_delta,"vpp_count":r["vpp_count"],"first":r["acceptance"][0] if r["acceptance"] else None,
                         "flow_effects":[(label,q["wait"],r["flow_stats"][ff["id"]]["wait"],q["delivered"],r["flow_stats"][ff["id"]]["delivered"])
                                         for _,_,_,ff,_,label,_ in sorted(transport_flows,key=lambda x:x[0],reverse=True) for q in [fs[ff["id"]]]
                                         if (q["wait"],q["delivered"])!=(r["flow_stats"][ff["id"]]["wait"],r["flow_stats"][ff["id"]]["delivered"])][:4],
                         "effects":effects,"family_label":FAMILIES[spec["family"]]})
        return attempted,skipped

    singles=[]
    groups=[[s for s in specs if s["family"]==f] for f in family_order]
    for i in range(max(map(len,groups),default=0)):
        singles.extend(group[i] for group in groups if i<len(group))
    attempted,skipped=run_specs(singles,complexity_budget if objective=="layout" else min(43,complexity_budget-min(5,complexity_budget//3)))
    first_combo=len(specs)
    # Only combine measures acting on the same transport pool and,
    # for multiple batch edits, consecutive legs of the same chain.
    # A missing baseline request on the downstream leg can be explained
    # by its upstream leg being delayed. Keep control runs for each measure.
    for _,pool,resource,msg in sorted(transport_edits,key=lambda x:x[0],reverse=True)[:2]:
        opts=[x for x in batch_edits if x[1]==config["resources"][pool[0][1]]["id"]][:6]
        staged=next((x for x in rows if x["edits"]==pool),None)
        reached=staged["seen_flows"] if staged else set()
        observed={f["id"] for _,_,_,f,_,_,_ in opts if fs[f["id"]]["requested"] or fs[f["id"]]["partial"]}
        pairs=[]
        for a in opts:
            for b in opts:
                if a[3]["dst"]==b[3]["src"] and {a[3]["id"],b[3]["id"]} & (observed | reached):
                    pairs.append([a,b])
        pairs.sort(key=lambda xs: hops[xs[-1][3]["dst"]])
        # Spend the limited budget on complete comparable groups first.
        for selected in pairs[:1] + [[x] for x in opts if fs[x[3]["id"]]["requested"] or fs[x[3]["id"]]["partial"]][:2]:
            edits=[]; names=[]
            for _,_,i,f,mul,label,_ in selected:
                edits.append(("flows",i,"items",{k:v//mul for k,v in f["items"].items()}))
                names.append(f"{label}: с {sum(f['items'].values())} до {sum(f['items'].values())//mul} ед.")
            route_text="; ".join(names)
            candidate("batch",edits,"Уменьшить две партии одной цепочки" if len(edits)==2 else f"Уменьшить партию {selected[0][5]}",
                      "Проверка передачи раньше, без изменения количества логистов.",route_text,
                      "Проверьте допустимый размер партии и дополнительные рейсы.")
            name=(f"Добавить логиста и уменьшить партии до участка «{nodes[selected[-1][3]['dst']]['name']}»"
                  if len(edits)==2 else f"Добавить логиста и уменьшить партию {selected[0][5]}")
            evidence=msg
            if len(edits)==2 and selected[0][3]["id"] in reached - observed:
                evidence+=f" Только после добавления логиста появился груз для перевозки {selected[0][5]}."
            candidate("combo",list(pool)+edits,name,evidence,
                      f"Добавить одну единицу ресурса «{resource}», чтобы сократить ожидание назначения. "
                      f"Уменьшить партии, чтобы передавать груз раньше ({route_text}). "
                      "Длительность операций не меняется.",
                      "Сверьте доступность и стоимость ресурса, допустимый размер партий и число дополнительных рейсов.")
    new_attempted,new_skipped=run_specs(specs[first_combo:], max(0,complexity_budget-attempted))
    attempted+=new_attempted;skipped+=new_skipped
    for row in rows:
        row["controls"]=[]
        if row["family"]!="combo":
            continue
        parts=[(name,[e for e in row["edits"] if e[0]==key])
               for key,name in (("resources","Только дополнительный ресурс"),("flows","Только изменение партий"))]
        controls=[]
        for name,edits in parts:
            trial=next((x for x in rows if x is not row and x["edits"]==edits),None)
            if trial:
                controls.append(trial)
                row["controls"].append((name,trial["result"]["accepted"],trial["first"]))
        def strictly_better_than(trial):
            if objective=="time":
                own, other = row["matched_delta"], trial["matched_delta"]
                return own is not None and (other is None or own<other)
            metric = "accepted" if objective=="output" else "profit"
            return row["result"][metric]>trial["result"][metric]
        if row["improves"] and (len(controls)!=2 or not all(strictly_better_than(x) for x in controls)):
            row["improves"]=False
            row["no_extra_effect"]=True
    rows.sort(key=lambda x:(x["improves"],x["tradeoff"],not x["exclude"],score(x["result"],x["matched_delta"],x["layout_effect"]),-len(x["edits"])), reverse=True)

    for i,n,st in st_rank[:4]:
        if not st["util"] and not sum(st["blocked"].values()):
            continue
        dominant=max(st["blocked"].items(),key=lambda x:x[1],default=None)
        findings.append(dict(title=n["name"], kind="Пост",
                             detail=f"Загрузка {st['util']}%; очередь {st['queue']} в среднем / {st['peak']} пик."
                             +(f" {dominant[0]}: {dominant[1]} с." if dominant else "")))
    for _,rid,i,f,mul,label,why in sorted(transport_flows,key=lambda x:x[0],reverse=True)[:3]:
        findings.append(dict(title=label, kind="Перевозка",detail=why))
    for rid,delay in transport_pressure.most_common(2):
        linked=[fs[f["id"]] for f in config["flows"] if f.get("resource")==rid]
        count=sum(q["assigned"] for q in linked)
        if not delay and not count:
            continue
        pending=sum(q["pending"] for q in linked); active=sum(q["active"] for q in linked)
        avg=round(sum(q["wait_total"] for q in linked)/count,2) if count else None
        findings.append(dict(title=config["resources"][ri[rid]]["name"],kind="Транспортный ресурс",
                             detail=f"Загрузка {stat_r[rid]['util']}%; назначено заявок {count}, без назначения {pending}, в работе к концу {active}."
                             +(f" Среднее ожидание среди назначенных: {avg} с." if avg is not None else "")))
    pos=[r for r in rows if r["improves"]]
    if layout_status=="scored" and not any(r["layout_effect"] for r in rows):
        layout_status="no_confirmed"
    # Put different mechanisms up front, not six near-identical settings.
    featured=[pos[0]] if pos else []
    for r in pos[1:]:
        if objective=="layout" and r["layout_effect"]:
            distinct=all(r["edits"][0][1]!=q["edits"][0][1] for q in featured)
        else:
            distinct=all(r["family"]!=q["family"] for q in featured)
        if distinct:
            featured.append(r)
        if len(featured)>=4:
            break
    if len(featured)<4:
        featured.extend([r for r in pos if r not in featured][:4-len(featured)])
    for i,r in enumerate(rows,1):
        r["choice"]=i
    for r in rows:
        r.pop("seen_flows",None)
    return dict(base=base,goal=GOALS[objective],findings=findings,operation_checks=operation_checks,variants=rows,featured=featured,
                attempted=attempted,skipped=skipped,eligible=len(rows),untried=len(specs)-attempted,layout_status=layout_status,
                others=[r for r in rows if r not in featured],positive=len(pos),trades=sum(r["tradeoff"] for r in rows),
                excluded=sum(bool(r["exclude"]) for r in rows),
                not_rankable=objective=="time" and base["vpp"] is None, baseline_first=base["acceptance"][0] if base["acceptance"] else None)


def candidates(config, horizon, target, base, objective):
    return analyze(config,horizon,target,base,objective)["variants"]
