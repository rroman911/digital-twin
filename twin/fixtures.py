def blank():
    return {"nodes":[],"flows":[],"materials":[],"resources":[],"routes":[],"origin":"synthetic","spatial":False,"price":0,"fixed":0}

def material(k,name,cost=0):
    return {"id":k,"name":name,"cost":cost}

def node(k,name,kind,x,y,**kwargs):
    return {"id":k,"name":name,"kind":kind,"x":x,"y":y,"capacity":0,**kwargs}

def link(k,a,b,m,q=1,r="",seconds=0):
    return {"id":k,"src":a,"dst":b,"items":{m:q},"resource":r,"seconds":seconds}

def packaging():
    c=blank()
    names=["Подготовка","Упаковка","Маркировка","Отгрузка"]
    c["materials"]=[material("m0","Заготовка",30)]+[material(f"m{i+1}",n) for i,n in enumerate(names)]
    c["resources"]=[{"id":f"machine{i}","name":f"Станок {i}","kind":"machine","qty":1,"rate":1200} for i in range(1,5)]
    c["nodes"]=[node("S","Склад","source",30,85,stock={"m0":5})]
    for i,(name,seconds) in enumerate(zip(names,(15,45,20,10)),1):
        c["nodes"].append(node(f"P{i}",name,"operation",30+150*i,85,seconds=seconds,inputs={f"m{i-1}":1},outputs={f"m{i}":1},uses={f"machine{i}":1}))
    c["nodes"].append(node("C","Получатель","sink",780,85,inputs={"m4":1}))
    c["flows"]=[link(f"f{i}",a,b,f"m{i}") for i,(a,b) in enumerate(zip(["S","P1","P2","P3","P4"],["P1","P2","P3","P4","C"]))]
    c["price"]=500; c["fixed"]=200
    return c

def venio():
    c=blank(); c["origin"]="mixed"
    names=["Корпус и нижняя крышка","Верхняя крышка","Дроссель","Тарелка и дроссель","Мембрана","Пробка","Сборка пульта","Установка болтов","Штуцеры и патрубок","Контроль качества"]
    seconds=[83,66,13,61,35,39,102,171,82,22]
    deps=[[],[1],[],[2,3],[],[],[4,5,6],[7],[8],[9]]
    roots=[1,3,5,6]
    c["materials"]=[material(f"raw{i}",f"Комплект РМ{i}",300) for i in roots]+[material(f"m{i}",names[i-1]) for i in range(1,10)]+[material("m10","Готовое изделие после ОТК")]
    c["resources"]=[{"id":f"r{i}","name":f"Оператор РМ{i}","kind":"worker","qty":1,"rate":800} for i in range(1,11)]
    c["resources"].append({"id":"log","name":"Логист","kind":"transport","qty":1,"rate":800,"start":"n1","speed":1,"load":2,"unload":2})
    xs=[30,135,135,250,250,250,365,480,595,710]
    ys=[90,90,200,90,200,310,90,90,90,90]
    for i in range(1,11):
        ins={f"m{j}":1 for j in deps[i-1]} or {f"raw{i}":1}
        k=node(f"n{i}",f"РМ{i} · {names[i-1]}","quality" if i==10 else "operation",xs[i-1],ys[i-1],
               seconds=seconds[i-1], inputs=ins, outputs={f"m{i}":1}, uses={f"r{i}":1})
        if i in roots: k["stock"]={f"raw{i}":10}
        c["nodes"].append(k)
        for j in deps[i-1]: c["flows"].append(link(f"f{j}_{i}",f"n{j}",f"n{i}",f"m{j}",2,"log",15))
    c["nodes"].append(node("C","Получатель","sink",820,90,inputs={"m10":1}))
    c["flows"].append(link("output","n10","C","m10"))
    c["spatial"]=True
    by={n["id"]:n for n in c["nodes"]}; fs=[f for f in c["flows"] if f["resource"]]
    load={(f["src"],f["dst"]) for f in fs}
    extra={(a,f["src"]) for a in {"n1"}|{f["dst"] for f in fs} for f in fs if a!=f["src"]}
    for a,b in sorted(load|extra):
        x,y=by[a]["x"],by[a]["y"]; xx,yy=by[b]["x"],by[b]["y"]
        c["routes"].append({"id":f"{a}_{b}","src":a,"dst":b,"meters":max(1,round((abs(xx-x)+abs(yy-y))/12,2)),
                            "points":[[x,y],[xx,y],[xx,yy]]})
    c["price"]=7100;c["fixed"]=1200
    return c

def venio_coordinates():
    """New teaching copies use the schematic scale; keep manual routes available."""
    c=venio()
    c.update(distance_mode="coordinates",units_per_meter=12)
    return c

PRESETS={"venio":("Фабрика процессов VENIO-C",venio_coordinates,1200,10),"pack":("Упаковочная линия",packaging,270,5)}
