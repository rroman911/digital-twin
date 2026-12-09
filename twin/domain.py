"""The production configuration is independent of the web layer."""
from math import hypot, isfinite
from heapq import heappop, heappush
from itertools import count
from collections import defaultdict, deque
from fractions import Fraction

KINDS = {"source", "operation", "buffer", "quality", "sink"}
ENGINE_VERSION = "0.3"
class BadModel(ValueError): pass
class Limit(ValueError): pass

def _validate(c, detailed=False):
    issues=[]
    class IssueMessages(list):
        def append(self, message):
            super().append(message)
            issues.append({"message":message, **location})
    errors=IssueMessages()
    location={}
    def scope(tab=None, collection="", uid="", field=""):
        nonlocal location
        location=({"tab":tab,"collection":collection,"uid":uid,"field":field} if tab else {})
    def check(ok,msg):
        if not ok: errors.append(msg)
    def integer(v,low=0,high=20000):
        return type(v) is int and low<=v<=high
    def number(v,lo=0,hi=1000000000):
        return type(v) in (float,int) and lo<=v<=hi and isfinite(v)
    def records(key,limit):
        rows=c.get(key,[])
        if not isinstance(rows,list) or len(rows)>limit or any(not isinstance(x,dict) for x in rows):
            errors.append(f"{key}: неверный список или превышен лимит {limit}."); return {}
        out={}
        for row in rows:
            k=row.get("id")
            if not isinstance(k,str) or not k or len(k)>48 or k in out:
                errors.append(f"{key}: пустой или повторяющийся ID."); continue
            out[k]=row
        return out
    def amounts(row,key,allowed,lo=1):
        v=row.get(key,{})
        if not isinstance(v,dict) or not all(k in allowed and integer(q,lo,5000) for k,q in v.items()):
            errors.append(f"{row.get('name',row.get('id'))}: неверные значения «{key}» (ID и целое количество)."); return {}
        return v
    if not isinstance(c,dict): return ["Ожидается объект конфигурации."]
    N,M,R,F=(records("nodes",60),records("materials",80),records("resources",60),records("flows",180))
    def ref(v,d): return isinstance(v,str) and v in d
    scope("graph")
    check(bool(N),"Добавьте узлы процесса.")
    check(any(n.get("kind") in ("operation","quality") for n in N.values()),"Добавьте хотя бы одну операцию.")
    check(any(n.get("kind")=="sink" for n in N.values()),"Добавьте получателя готовой продукции.")
    scope("finance","cfg","","fixed")
    check(number(c.get("fixed",0)) and number(c.get("price",0)),"Затраты и цена должны быть неотрицательными числами.")
    scope("finance","cfg","","origin")
    check(c.get("origin","synthetic") in ('synthetic','normative','actual','mixed'),"Укажите источник исходных данных.")
    scope("flows","cfg","","spatial")
    check(type(c.get("spatial",False)) is bool,"Флаг пространственного режима должен быть логическим.")
    for m in M.values():
        scope("materials","materials",m["id"],"cost")
        check(number(m.get("cost",0)),f"«{m.get('name',m['id'])}»: некорректная цена материала.")
    for r in R.values():
        k=r['id']; scope("resources","resources",k,"kind"); check(r.get("kind") in ("worker","machine","transport"),f"{k}: неверный тип ресурса.")
        scope("resources","resources",k,"qty")
        check(integer(r.get("qty"),1,50) and number(r.get("rate",0)),f"{k}: неверное количество или ставка.")
        if r.get("kind")=="transport" and c.get("spatial"):
            field="start" if not ref(r.get("start"),N) else "speed" if not number(r.get("speed"),0.01,100) else "load" if not integer(r.get("load",0)) else "unload"
            scope("resources","resources",k,field)
            check(ref(r.get("start"),N) and number(r.get("speed"),0.01,100) and
                integer(r.get("load",0)) and integer(r.get("unload",0)),f"«{r.get('name',k)}»: задайте стартовую точку, скорость и времена обслуживания.")
    for k,n in N.items():
        name=n.get("name")
        label=f"«{name}»" if isinstance(name,str) and name.strip() else f"Узел {k}"
        scope("graph","nodes",k,"name")
        check(n.get("kind") in tuple(KINDS),f"{label}: неверный тип узла.")
        check(isinstance(n.get("name"),str) and 0<len(n["name"])<=100,f"{label}: укажите название.")
        scope("graph","nodes",k,"x" if not number(n.get("x"),0,10000) else "y")
        check(number(n.get("x"),0,10000) and number(n.get("y"),0,10000),f"{label}: неверные координаты.")
        scope("stocks","nodes",k,"capacity")
        cap=n.get("capacity",0); check(integer(cap,0,50000),f"{label}: неверная вместимость.")
        scope("stocks","nodes",k,"stock")
        stock=amounts(n,"stock",M,0)
        check(not cap or not isinstance(cap,int) or sum(stock.values())<=cap,f"{label}: начальный запас больше вместимости.")
        scope("graph","nodes",k,"inputs")
        i=amounts(n,"inputs",M)
        scope("graph","nodes",k,"outputs")
        o=amounts(n,"outputs",M)
        scope("graph","nodes",k,"uses")
        u=amounts(n,"uses",R)
        if n.get("kind") in ("operation","quality"):
            scope("graph","nodes",k,"seconds")
            check(integer(n.get("seconds"),1,86400),f"{label}: длительность должна быть положительной.")
            if "norm_seconds" in n:
                scope("graph","nodes",k,"norm_seconds")
                check(number(n["norm_seconds"],0.01,86400),
                      f"{label}: норматив цикла должен быть числом от 0,01 до 86 400 с или поле должно остаться пустым.")
            scope("graph","nodes",k,"inputs" if not i else "outputs")
            check(bool(i) and bool(o),f"{label}: задайте входы и выходы.")
            scope("graph","nodes",k,"extra" if not number(n.get("extra",0)) else "reject")
            check(number(n.get("extra",0)) and integer(n.get("reject",0)),f"{label}: неверная стоимость или период брака.")
            if n["kind"]=="quality" and "reject_pct" in n:
                scope("graph","nodes",k,"reject_pct")
                check(number(n["reject_pct"],0,100),f"{label}: доля брака должна быть числом от 0 до 100%.")
            scope("graph","nodes",k,"uses")
            for r,q in u.items():
                qty=R[r].get("qty")
                check(integer(qty,1,50) and q<=qty and R[r].get("kind")!="transport",f"{label}: нет нужного количества производственного ресурса {r}.")
        scope("graph","nodes",k,"inputs")
        if n.get("kind")=="sink": check(bool(i),f"{label}: укажите материал и количество в поле «Вход / приёмка за цикл».")
        scope("stocks","nodes",k,"capacity")
        if type(cap) is int and cap>0 and n.get("kind") in ("operation","quality","sink"):
            check(sum(i.values())<=cap,f"{k}: полный набор входов больше вместимости узла.")
            check(sum(o.values())<=cap,f"{k}: полный выход за цикл больше вместимости узла.")
        if n.get("refill"):
            scope("stocks","nodes",k,"refill")
            check(n.get("kind")=="source",f"{k}: внешнее пополнение доступно только для источника.")
            spec=n["refill"]
            check(isinstance(spec,dict) and ref(spec.get("material"),M) and integer(spec.get("threshold")) and
                  integer(spec.get("qty"),1,5000) and integer(spec.get("seconds"),1,86400),f"{k}: неверные настройки пополнения.")
    scope("stocks")
    check(sum(sum(v.values()) for n in N.values() for v in [n.get("stock",{})] if isinstance(v,dict) and all(type(q) is int for q in v.values()))<=50000,
          "Суммарный начальный запас превышает 50 000 единиц.")
    graph=defaultdict(list); reverse=defaultdict(list); demands={}
    for k,f in F.items():
        scope("flows","flows",k,"src")
        a,b=f.get("src"),f.get("dst")
        if not (ref(a,N) and ref(b,N) and a!=b and N[a].get("kind")!="sink"):
            errors.append(f"{k}: укажите разные существующие узлы; выход из получателя недопустим."); continue
        graph[a].append(b); reverse[b].append(a)
        tag=f"Поток «{N[a].get('name',a)} → {N[b].get('name',b)}»"
        scope("flows","flows",k,"items")
        item=amounts(f,"items",M); demands[k]=item; check(bool(item),f"{tag}: задайте состав партии (материал и количество).")
        cap=N[b].get("capacity")
        check(not isinstance(cap,int) or not cap or sum(item.values())<=cap,f"{tag}: партия больше вместимости получателя.")
        scope("flows","flows",k,"resource")
        r=f.get("resource","")
        check(not r or (ref(r,R) and R[r].get("kind")=="transport"),f"{k}: используйте ресурс типа «транспорт».")
        scope("flows","flows",k,"seconds")
        check(integer(f.get("seconds",0),0,86400),f"{k}: неверная длительность доставки.")
    order=[]; seen={}; cyclic=False
    def visit(k):
        nonlocal cyclic
        if seen.get(k)==1: cyclic=True; return
        if seen.get(k)==2: return
        seen[k]=1
        for to in graph[k]: visit(to)
        seen[k]=2; order.append(k)
    for k in N: visit(k)
    scope("graph")
    check(not cyclic,"Технологический граф содержит цикл.")
    if not cyclic and not errors:
        available={k:{m for m,q in n.get("stock",{}).items() if q>0} for k,n in N.items()}
        for k in reversed(order):
            n=N[k]; ins=set(n.get("inputs",{}))
            if n["kind"] in ("operation","quality","sink"):
                scope("graph","nodes",k,"inputs")
                for m in sorted(ins-available[k]): errors.append(f"{n['name']}: нет источника материала {M[m].get('name',m)}.")
            if n["kind"] in ("operation","quality") and ins<=available[k]:
                available[k].update(n.get("outputs",{}))
            if n["kind"]=="source" and n.get("refill"): available[k].add(n["refill"]["material"])
            for f in F.values():
                if f["src"]==k:
                    for m in demands[f["id"]]:
                        if m in available[k]: available[f["dst"]].add(m)
                        else:
                            scope("flows","flows",f["id"],"items")
                            errors.append(f"Поток «{N[k]['name']} → {N[f['dst']]['name']}»: материал «{M[m].get('name',m)}» недоступен в исходном узле.")
        useful=set()
        def trace(k):
            if k in useful: return
            useful.add(k)
            for x in reverse[k]: trace(x)
        for k,n in N.items():
            if n["kind"]=="sink": trace(k)
        for k,n in N.items():
            if n["kind"] in ("operation","quality") and k not in useful:
                scope("graph","nodes",k)
                errors.append(f"{n['name']}: нет пути к получателю.")
    if c.get("spatial") and c.get("distance_mode","manual")=="coordinates":
        scope("flows","cfg","","units_per_meter")
        check(number(c.get("units_per_meter"),.01,10000),
              "Потоки и логистика: укажите масштаб от 0,01 до 10 000 единиц схемы на метр.")
    if c.get("spatial") and c.get("distance_mode","manual") not in ("manual","coordinates"):
        scope("flows","cfg","","distance_mode")
        errors.append("Потоки и логистика: выберите способ расчёта расстояния.")
    if c.get("spatial") and c.get("distance_mode","manual")=="manual" and not errors:
        scope("flows","cfg","","manualRoutes")
        routes=records("routes",240)
        have=set()
        for r in routes.values():
            a,b=r.get("src"),r.get("dst"); points=r.get("points",[])
            ok=ref(a,N) and ref(b,N) and a!=b and number(r.get("meters"),.01,100000) and isinstance(points,list) and 2<=len(points)<=50 and all(isinstance(p,list) and len(p)==2 and all(number(x,0,10000) for x in p) for p in points)
            if ok: ok=points[0]==[N[a]["x"],N[a]["y"]] and points[-1]==[N[b]["x"],N[b]["y"]] and (a,b) not in have
            scope("flows","routes",r["id"],"meters")
            check(ok,f"Маршрут «{N.get(a,{}).get('name','Начало') if isinstance(a,str) else 'Начало'} → {N.get(b,{}).get('name','Конец') if isinstance(b,str) else 'Конец'}»: проверьте длину, координаты концов и уникальность маршрута.")
            if ok: have.add((a,b))
        for rid,r in R.items():
            fs=[f for f in F.values() if f.get("resource")==rid]
            if not fs: continue
            origins={r["start"]}|{f["dst"] for f in fs}
            for f in fs:
                scope("flows","cfg","","manualRoutes")
                for a,b in sorted({(f["src"],f["dst"])}|{(o,f["src"]) for o in origins if o!=f["src"]}):
                    check((a,b) in have,f"«{r.get('name',rid)}»: добавьте маршрут «{N[a]['name']} → {N[b]['name']}».")
    return issues if detailed else list(dict.fromkeys(errors))

def validation_issues(c):
    try:
        if not isinstance(c,dict): return [{"message":"Ожидается объект конфигурации."}]
        return _validate(c, detailed=True)
    except (TypeError, KeyError, ValueError, OverflowError):
        return [{"message":"Структура конфигурации некорректна. Проверьте типы и связи."}]

def validate(c):
    try:
        return _validate(c)
    except (TypeError, KeyError, ValueError, OverflowError):
        return ["Структура конфигурации некорректна. Проверьте типы и связи."]

def run_model(c,horizon,target,include_log=True,max_events=100000):
    problems=validate(c)
    if problems: raise BadModel("\n".join(problems))
    if type(horizon) is not int or not 1<=horizon<=86400 or type(target) is not int or not 1<=target<=20000:
        raise BadModel("Горизонт 1–86 400 с, план 1–20 000 изделий.")
    N,M,R,F=({x["id"]:x for x in c.get(k,[])} for k in ("nodes","materials","resources","flows"))
    spatial = c.get("spatial")
    coordinate_distances = spatial and c.get("distance_mode")=="coordinates"
    routes={(x["src"],x["dst"]):x for x in c.get("routes",[])} if spatial and not coordinate_distances else {}

    def route(src,dst):
        key=(src,dst)
        if coordinate_distances and src!=dst and key not in routes:
            a,b=N[src],N[dst]
            meters=hypot(a["x"]-b["x"],a["y"]-b["y"])/c["units_per_meter"]
            routes[key]={"id":f"coord:{len(src)}:{src}{dst}","src":src,"dst":dst,"meters":meters,
                         "points":[[a["x"],a["y"]],[b["x"],b["y"]]]}
        return routes.get(key)
    stock={k:defaultdict(deque) for k in N}; reserved=defaultdict(int)
    held=defaultdict(lambda:defaultdict(int)); held_cost=defaultdict(float)
    claimed=defaultdict(lambda:defaultdict(int))
    used=defaultdict(int); busy=set(); replenishing=set()
    stations={k:dict(busy=0,queue=0,peak=0,blocked=defaultdict(float),done=0) for k,n in N.items() if n["kind"] in ("operation","quality")}
    transport={r:[v.get("start")]*v["qty"] for r,v in R.items() if v["kind"]=="transport"}
    occupied={r:set() for r in transport}
    flow_stats={k:dict(requested=0,assigned=0,delivered=0,wait_total=0.,max_wait=0.,active=0) for k,f in F.items() if f.get("resource")}
    resource_blocked=defaultdict(float)
    position=transport
    for k,n in N.items():
        for m,q in n.get("stock",{}).items(): stock[k][m].extend([(None,M[m].get("cost",0))]*q)
    calendar=[]; serial=count(); requests=deque()
    log=[]; legs=[]; accepts=[]; durations=[]; acceptance_vpp=[]
    costs=defaultdict(float)
    quality={k:dict(id=k,name=n["name"],checked=0,rejected=0) for k,n in N.items() if n["kind"]=="quality"}
    quality_rates={k:Fraction(str(N[k]["reject_pct"]))/100 for k in quality if "reject_pct" in N[k]}
    quality_progress=defaultdict(int)
    waits=[]; trips=0; manufactured=0; rejected=0; t=0; last=0; steps=0; counts=0; transit_value=0.; active_value=0.
    reason_prev={}
    def nz(k): return sum(map(len,stock[k].values()))+sum(held[k].values())
    def space(k,qty,credit=0):
        cap=N[k].get("capacity",0)
        return cap==0 or nz(k)+reserved[k]+qty-credit<=cap
    def free(k,m): return len(stock[k][m])-claimed[k][m]
    def available(k,items): return all(free(k,m)>=q for m,q in items.items())
    def remove(k,items): return {m:[stock[k][m].popleft() for _ in range(q)] for m,q in items.items()}
    def put(k,items):
        for m,tokens in items.items(): stock[k][m].extend(tokens)
    def size(items): return sum(items.values())
    def value(items): return sum(cost for tokens in items.values() for _,cost in tokens)
    def push(when,kind,payload): heappush(calendar,(round(when,6),next(serial),kind,payload))
    def ev(kind,detail):
        nonlocal counts
        counts+=1
        if counts>max_events: raise Limit(f"Достигнут предел {max_events} событий. Сократите горизонт или размер модели.")
        if include_log and len(log)<12000: log.append({"t":t,"kind":kind,"detail":detail})
    def reason(k):
        n=N[k]; req=n.get("inputs",{})
        if not available(k,req): return "Нет входных материалов"
        if any(used[r]+q>R[r]["qty"] for r,q in n.get("uses",{}).items()): return "Ресурс занят"
        if not space(k,size(n.get("outputs",{})),size(req)): return "Выходной буфер заполнен"
        return ""
    def wait_state():
        return {k:("Работает" if k in busy else reason(k)) for k in stations}
    def accumulate(now):
        nonlocal last
        d=now-last
        if not d: return
        for k,s in stations.items():
            req=N[k].get("inputs",{})
            q=min((free(k,m)//v for m,v in req.items()),default=0)
            s["queue"]+=q*d; s["peak"]=max(s["peak"],q)
            state="Работает" if k in busy else reason(k)
            if state=="Работает": s["busy"]+=d
            elif state:
                s["blocked"][state]+=d
                if state=="Ресурс занят":
                    for r,q in N[k].get("uses",{}).items():
                        if used[r]+q>R[r]["qty"]: resource_blocked[r]+=d
        for r,q in used.items(): costs["busy:"+r]+=q*d
        last=now
    def explanation():
        for k,why in wait_state().items():
            if why!=reason_prev.get(k):
                if why and why!="Работает": ev("Ожидание",f"{N[k]['name']}: {why.lower()}.")
                reason_prev[k]=why
    def auto_refill():
        for k,n in N.items():
            f=n.get("refill")
            if f and k not in replenishing and (len(stock[k][f["material"]])+held[k][f["material"]])<=f["threshold"] and space(k,f["qty"]):
                replenishing.add(k); reserved[k]+=f["qty"]
                push(t+f["seconds"],"refill",(k,f["material"],f["qty"]))
                ev("Пополнение заказано",f"{n['name']}: {f['qty']} ед.")
    def assign(f,idx,made):
        nonlocal transit_value
        a,b=f["src"],f["dst"]; r=f["resource"]; spec=R[r]; q=size(f["items"])
        for m,num in f["items"].items(): claimed[a][m]-=num
        tokens=remove(a,f["items"]); reserved[b]+=q
        occupied[r].add(idx); used[r]+=1; waits.append(t-made)
        fs=flow_stats[f["id"]]; fs["assigned"]+=1; fs["active"]+=1
        fs["wait_total"]+=t-made; fs["max_wait"]=max(fs["max_wait"],t-made)
        start=position[r][idx]
        if spatial:
            empty=route(start,a); loaded=route(a,b)
            te=t+(empty["meters"]/spec["speed"] if empty else 0)
            tp=te+spec.get("load",0); tl=tp+loaded["meters"]/spec["speed"]
            for m,ts in tokens.items(): held[a][m]+=len(ts)
            held_cost[a]+=value(tokens)
            if empty: push(te,"leg",(empty,False,r,idx))
            push(tp,"pickup",(a,tokens)); push(tl,"leg",(loaded,True,r,idx))
            end=tl+spec.get("unload",0)
        else:
            transit_value+=value(tokens)
            end=t+f.get("seconds",0)
        ev("Логист назначен",f"{spec.get('name',r)} №{idx+1}, из {N.get(start,{}).get('name',start or 'текущей точки')}: {N[a]['name']} → {N[b]['name']}. Ожидание {round(t-made,2)} с.")
        push(end,"delivery",(f,tokens,r,idx))
    def dispatch(instant_only=False):
        nonlocal transit_value,requests
        moved=False
        for f in F.values():
            k=f["id"]; a,b=f["src"],f["dst"]; q=size(f["items"])
            r=f.get("resource"); delay=f.get("seconds",0)
            if instant_only and (r or delay): continue
            if r:
                lots=min(free(a,m)//v for m,v in f["items"].items())
                if lots<=0: continue
                # A batch joins FIFO when complete, even if the worker is busy.
                # Reserve its stock once, group simultaneous identical requests.
                for m,num in f["items"].items(): claimed[a][m]+=num*lots
                requests.append((t,k,lots)); flow_stats[k]["requested"]+=lots
                ev("Заявка на перевозку",f"{N[a]['name']} → {N[b]['name']} · партий: {lots}, по {q} ед.")
            else:
                if not available(a,f["items"]) or not space(b,q): continue
                tokens=remove(a,f["items"]); reserved[b]+=q
                transit_value+=value(tokens)
                if delay: push(t+delay,"delivery",(f,tokens,None,None))
                else: arrive(f,tokens,None,None)
                if delay: ev("Партия отправлена",f"{N[a]['name']} → {N[b]['name']} · {q} ед.")
            moved=True
        if instant_only or not any(len(occupied[k])<len(units) for k,units in transport.items()):
            return moved
        waiting=deque()
        while requests:
            made,k,lots=requests.popleft()
            f=F[k]; b=f["dst"]; r=f["resource"]; q=size(f["items"])
            if lots and space(b,q):
                idle=[i for i in range(R[r]["qty"]) if i not in occupied[r]]
                for idx in idle:
                    if not lots or not space(b,q): break
                    assign(f,idx,made)
                    lots-=1; moved=True
            if lots: waiting.append((made,k,lots))
        requests=waiting
        return moved
    def arrive(f,tokens,r,idx):
        nonlocal trips,transit_value
        b=f["dst"]; reserved[b]-=size(f["items"]); put(b,tokens); transit_value-=value(tokens)
        if r:
            occupied[r].remove(idx); used[r]-=1; position[r][idx]=b; trips+=1
            fs=flow_stats[f["id"]]; fs["delivered"]+=1; fs["active"]-=1
        ev("Доставка" if r else "Передача партии",f"{N[f['src']]['name']} → {N[b]['name']}: {size(f['items'])} ед.")
    def accept(k,n):
        req=n["inputs"]; moved=False
        while available(k,req):
            pack=remove(k,req); born=[b for tokens in pack.values() for b,_ in tokens if b is not None]
            accepts.append(t)
            acceptance_vpp.append(t-min(born) if born else None)
            if born: durations.append(acceptance_vpp[-1])
            costs["materials"]+=value(pack)
            ev("Принято изделие",f"{n['name']} · №{len(accepts)}")
            moved=True
        return moved
    def process_step():
        nonlocal active_value
        moved=False
        for k,n in N.items():
            kind=n["kind"]; req=n.get("inputs",{})
            if kind=="sink":
                moved=accept(k,n) or moved
            if kind not in ("operation","quality") or k in busy or reason(k): continue
            pack=remove(k,req); base=value(pack); active_value+=base
            born=[b for tokens in pack.values() for b,_ in tokens if b is not None]
            entered=min(born,default=t); output=n["outputs"]; reserved[k]+=size(output)
            for r,q in n.get("uses",{}).items(): used[r]+=q
            busy.add(k); push(t+n["seconds"],"finish",(k,entered,base))
            supply=", ".join(f"{M[m].get('name',m)} × {v}" for m,v in req.items())
            staff=", ".join(f"{R[r].get('name',r)} × {q}" for r,q in n.get("uses",{}).items())
            ev("Операция начата",f"{n['name']} · {n['seconds']} с. Списано: {supply}."+(f" Занято: {staff}." if staff else ""))
            moved=True
        return moved
    def consume(k):
        nonlocal active_value, rejected, manufactured
        node,entered,base=k; n=N[node]; output=n["outputs"]; res=stations[node]
        active_value-=base
        reserved[node]-=size(output); busy.remove(node); res["done"]+=1
        costs["operation"]+=n.get("extra",0)
        for r,q in n.get("uses",{}).items(): used[r]-=q
        quantity=size(output); unit=base/quantity
        good=output
        if node in quality:
            manufactured+=quantity
            quality[node]["checked"]+=quantity
            if node in quality_rates:
                p=quality_rates[node]
                good={}
                for m,q in output.items():
                    # Preserve the selected rate for each product even with mixed-output batches.
                    # A cumulative integer counter gives floor(total_checked * p) exactly.
                    key=(node,m); old=quality_progress[key]; new=old+q
                    bad=(new*p.numerator)//p.denominator-(old*p.numerator)//p.denominator
                    quality_progress[key]=new
                    if q>bad: good[m]=q-bad
            elif n.get("reject") and res["done"]%n["reject"]==0:
                good={}
            bad=quantity-size(good)
            if bad:
                rejected+=bad; quality[node]["rejected"]+=bad
                costs["materials"]+=base if bad==quantity else unit*bad
                ev("Брак",f"{n['name']}: {bad} из {quantity} ед. отбраковано. Эти единицы списаны и не передаются дальше.")
                if not good: return
        put(node,{m:[(entered,unit)]*q for m,q in good.items()})
        products=", ".join(f"{M[m].get('name',m)} × {q}" for m,q in good.items())
        ev("Операция завершена",f"{n['name']} · на выходе: {products}; ресурс освобождён.")
    push(0,"initial",None)
    while calendar and calendar[0][0]<=horizon:
        t=calendar[0][0]; accumulate(t)
        while True:
            while calendar and calendar[0][0]==t:
                _,_,kind,z=heappop(calendar); steps+=1
                if steps>max_events: raise Limit("Превышен лимит событий.")
                if kind=="finish": consume(z)
                if kind=="delivery": arrive(*z)
                if kind=="pickup":
                    a,tokens=z
                    for m,ts in tokens.items(): held[a][m]-=len(ts)
                    price=value(tokens)
                    held_cost[a]-=price; transit_value+=price
                    ev("Погрузка завершена",f"{N[a]['name']} · в пути {sum(map(len,tokens.values()))} ед.")
                if kind=="leg":
                    rr,loaded,r,idx=z
                    legs.append({**rr,"loaded":loaded,"time":t,"resource":r,"worker":idx+1})
                    ev("Участок завершён",f"{N[rr['src']]['name']} → {N[rr['dst']]['name']}: {rr['meters']} м, {'с грузом' if loaded else 'без груза'}.")
                if kind=="refill":
                    k,m,q=z; reserved[k]-=q; replenishing.remove(k)
                    put(k,{m:[(None,M[m].get("cost",0))]*q}); ev("Запас пополнен",f"{N[k]['name']} · {q} ед.")
            if t==horizon:
                # Close zero-time handoffs and acceptance, even through buffers.
                # No operation, timed transfer, refill or transport starts at T.
                while True:
                    accepted_now=False
                    for k,n in N.items():
                        if n["kind"]=="sink": accepted_now=accept(k,n) or accepted_now
                    if not dispatch(instant_only=True) and not accepted_now: break
                break
            move=process_step()
            moving=dispatch()
            auto_refill()
            if not move and not moving and not (calendar and calendar[0][0]==t): break
        explanation()
    accumulate(horizon)
    stats=[]
    for k,s in stations.items():
        blocked={why:round(v,2) for why,v in s["blocked"].items()}
        stats.append({"id":k,"name":N[k]["name"],"done":s["done"],"util":round(100*s["busy"]/horizon,2),"idle":round(horizon-s["busy"],2),"queue":round(s["queue"]/horizon,3),"peak":s["peak"],"blocked":blocked,"nominal":round(size(N[k]["outputs"])*3600/N[k]["seconds"],2),"bottleneck":s["busy"]>=.9*horizon or s["queue"]>=horizon})
    for k,fs in flow_stats.items():
        f=F[k]
        fs.update(pending=fs["requested"]-fs["assigned"],
                  wait=round(fs["wait_total"]/fs["assigned"],2) if fs["assigned"] else None,
                  max_wait=round(fs["max_wait"],2),
                  partial=sum(max(0,free(f["src"],m)) for m in f["items"])
                          if not available(f["src"],f["items"]) else 0)
    resource=[]
    for k,r in R.items():
        occupied_s=costs["busy:"+k]
        resource.append({"id":k,"blocked":round(resource_blocked[k],2),"name":r.get("name",k),"util":round(100*occupied_s/(r["qty"]*horizon),2),"idle":round(r["qty"]*horizon-occupied_s,2)})
    net=costs["materials"]+costs["operation"]+c.get("fixed",0)+sum(r.get("rate",0)*r["qty"]*horizon/3600 for r in R.values())
    turnover=c.get("price",0)*len(accepts)
    quantities={k:{m:len(st[m])+held[k][m] for m in set(st)|set(held[k]) if len(st[m])+held[k][m]}
                for k,st in stock.items()}
    result={"engine":ENGINE_VERSION,"accepted":len(accepts),"acceptance":accepts,"made":manufactured or len(accepts)+rejected,"rejected":rejected,
            "quality":[{**row,"good":row["checked"]-row["rejected"],
                        "rate":round(100*row["rejected"]/row["checked"],2) if row["checked"] else None,
                        "configured_rate":N[k].get("reject_pct",None if N[k].get("reject") else 0),
                        "legacy_every":N[k].get("reject",0) if k not in quality_rates else 0}
                       for k,row in quality.items()],
            "plan":round(100*len(accepts)/target,2),"rate":round(len(accepts)*3600/horizon,2),
            "takt":round(horizon/target,2),"vpp":round(sum(durations)/len(durations),2) if durations else None,
            "station":stats,"resource":resource,"log":log,"events":counts,"routes":legs,"stocks":quantities,"flow_stats":flow_stats,"vpp_count":len(durations),"acceptance_vpp":acceptance_vpp,
            "pending":sum(lots for _,_,lots in requests),"trips":trips,"empty":round(sum(x["meters"] for x in legs if not x["loaded"]),2),
            "loaded":round(sum(x["meters"] for x in legs if x["loaded"]),2),
            "wait":round(sum(waits)/len(waits),2) if waits else None,"cost":round(net,2),
            "revenue":round(turnover,2),"profit":round(turnover-net,2),
            "unit":round(net/len(accepts),2) if accepts else None,
            "wip_value":round(max(0,sum(value(st)+held_cost[k] for k,st in stock.items() if N[k]["kind"] not in ("source","sink"))+active_value+transit_value),2),
            "diagnostic":("События закончились раньше горизонта, а план не выполнен. Проверьте запасы и причины ожидания."
             if not calendar and t<horizon and len(accepts)<target else
             "Смена закончилась; незавершённые работы не включены в выпуск." if calendar else
             "Все доступные события обработаны до горизонта.")}
    return result
