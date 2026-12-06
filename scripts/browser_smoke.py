from playwright.sync_api import sync_playwright
from pathlib import Path
import os,uuid
BASE=os.getenv("DT_TEST_URL","http://127.0.0.1:8000")
SHOTS=os.getenv("DT_TEST_SHOTS")
def shot(page,name):
    if SHOTS:
        directory=Path(SHOTS); directory.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(directory/name),full_page=True)
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),args=["--no-sandbox","--disable-dev-shm-usage","--single-process","--disable-gpu"],headless=True)
    page=browser.new_page(viewport={"width":1440,"height":1080})
    fail=[]
    page.on("pageerror",lambda e: fail.append(str(e)))
    page.goto(BASE.rstrip("/")+"/")
    shot(page,"dt2-login.png")
    page.get_by_role("link",name="Создать учётную запись").click()
    page.locator("#id_username").fill("test_"+uuid.uuid4().hex[:12])
    page.locator("#id_password1").fill("randomStrong_0932")
    page.locator("#id_password2").fill("randomStrong_0932")
    page.get_by_role("button",name="Зарегистрироваться").click()
    page.get_by_role("heading",name="Мои модели").wait_for()
    page.get_by_label("Название новой модели").fill("Линия резки — с нуля")
    page.get_by_role("button",name="Создать пустую модель").click()
    page.get_by_text("Пустая схема",exact=True).wait_for()
    def button(name): return page.get_by_role("button",name=name,exact=True)
    def gbutton(act): return page.locator("button[data-act="+act+"]")
    def tab(name): button(name).click()
    tab("Материалы")
    gbutton("material").click()
    page.get_by_label("Название",exact=True).last.fill("Лист")
    gbutton("material").click()
    page.get_by_label("Название",exact=True).last.fill("Панель")
    tab("Процесс")
    button("+ Источник").click()
    button("+ Операция").click()
    page.get_by_label("Название",exact=True).last.fill("Резка")
    page.get_by_label("Длительность, с").fill("50")
    def add(name,material,value=None,scope=None):
        scope=scope or page
        selector=scope.get_by_label("Добавить позицию: "+name,exact=True)
        selector.select_option(label=material)
        selector.locator("..").locator("button").click()
        if value is not None: scope.get_by_label(name+" "+material,exact=True).fill(str(value))
    add("Вход / приёмка за цикл","Лист")
    add("Выход за цикл","Панель")
    cut=page.locator("[data-node]").nth(1).get_attribute("data-node")
    button("+ Получатель").click()
    button("Проверить").click()
    warning=page.get_by_role("alert").inner_text()
    assert "«Получатель 3»: укажите материал и количество" in warning,warning
    page.locator("[data-node]").nth(2).click()
    add("Вход / приёмка за цикл","Панель")
    sink=page.locator("[data-node]").nth(2).get_attribute("data-node")
    tab("Запасы")
    add("Начальный запас","Лист",5,page.locator(".edit-group").nth(0))
    tab("Процесс")
    def center(locator):
        b=locator.bounding_box()
        assert b,locator
        return (b["x"]+b["width"]/2,b["y"]+b["height"]/2)
    def drag(a,b):
        page.mouse.move(*a)
        page.mouse.down()
        page.mouse.move(*b,steps=12)
        page.mouse.up()
    source=page.locator("[data-node]").nth(0).get_attribute("data-node")
    def n(id): return page.locator('[data-node="'+id+'"]')
    def connector(id): return page.locator('[data-port="'+id+'"]')
    drag(center(connector(source)),center(n(cut)))
    page.locator(".focused-flow").wait_for()
    assert page.locator(".focused-flow input[data-map]").count()==1
    button("← К схеме").click()
    connector(cut).focus()
    page.keyboard.press("Enter")
    n(sink).focus()
    page.keyboard.press("Enter")
    page.locator(".focused-flow").wait_for()
    assert page.locator(".focused-flow input[data-map]").count()==1
    button("← К схеме").click()
    assert page.locator("[data-edge]").count()==2
    for node_id in (source,cut,sink):
        edge_d=[p.get_attribute("d") for p in page.locator(".flow-edge .edge").all()]
        x,y=center(n(node_id))
        old_transform=n(node_id).locator("..").get_attribute("transform")
        drag((x,y),(x+18,y+47))
        assert n(node_id).locator("..").get_attribute("transform")!=old_transform
        values=(float(page.get_by_label("X",exact=True).input_value()),float(page.get_by_label("Y",exact=True).input_value()))
        assert values[1]>80,values
        assert [p.get_attribute("d") for p in page.locator(".flow-edge .edge").all()]!=edge_d
    # Dropping outside a node does not create an edge.
    x,y=center(connector(source))
    drag((x,y),(x+40,y+85))
    assert page.locator("[data-edge]").count()==2
    # Both original directions are retained.
    assert "Источник" in page.locator("[data-edge]").nth(0).get_attribute("aria-label")
    assert "Получатель" in page.locator("[data-edge]").nth(1).get_attribute("aria-label")
    shot(page,"dt3-editor.png")
    button("Сохранить").click()
    import json
    initial=json.loads(page.locator("#initial-config").text_content())
    assert all(v["y"]>80 for v in initial["nodes"])
    assert [(f["src"],f["dst"]) for f in initial["flows"]]==[(source,cut),(cut,sink)]
    page.get_by_role("link",name="К симуляции →").click()
    page.get_by_label("Продолжительность, с").fill("200")
    page.get_by_label("План выпуска, шт.").fill("5")
    button("Запустить симуляцию").click()
    page.get_by_text("4 / 5",exact=True).wait_for()
    before=page.locator("#trace-line").inner_text()
    button("Следующее событие →").click()
    assert page.locator("#trace-line").inner_text()!=before
    assert page.locator("#chart path").count()==1
    base=page.url
    page.get_by_role("link",name="К полному журналу ↓").click()
    assert page.locator("#trace-details").get_attribute("open") is not None
    page.locator("#trace-body tr").first.wait_for()
    shot(page,"dt31-journal.png")
    page.get_by_label("Фильтр по событию или узлу").fill("Принято изделие")
    assert page.locator("#trace-body tr").count()==4
    assert all("Принято изделие" in row.inner_text() for row in page.locator("#trace-body tr").all())
    page.locator("#trace-details summary").click()
    shot(page,"dt2-result.png")
    page.get_by_role("link",name="Стратегия оптимизации").click()
    button("Рассчитать варианты").click()
    page.get_by_text("Что замерить на операциях").click()
    assert page.get_by_text("Замерьте цикл с конкретным способом работы",exact=False).first.is_visible()
    assert page.locator(".opt-variant").count()==0
    page.locator("#operation-trial > summary").click()
    trial=page.locator("#operation-trial")
    trial.get_by_label("Операция",exact=True).select_option(cut)
    trial.get_by_label("Что изменится в работе").fill("Другой инструмент для резки")
    trial.get_by_label("Полный цикл с новым способом, с").fill("40")
    trial.get_by_label("Откуда взято время").select_option("estimate")
    button("Проверить способ и сравнить с базой").click()
    assert page.get_by_role("heading",name="Сравнение с базовым сценарием").is_visible()
    assert page.get_by_text("Условное время для проверки",exact=False).is_visible()
    button("Сохранить сценарий и расчёт").click()
    assert page.get_by_role("heading",name="Сравнение сценариев").is_visible()
    assert "4" in page.get_by_role("row").nth(1).inner_text()
    assert "5" in page.get_by_role("row").nth(1).inner_text()
    shot(page,"dt2-compare.png")
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not fail,fail
    page.set_viewport_size({"width":1440,"height":1080})
    page.get_by_role("link",name="Мои модели",exact=False).click()
    button("Шаблон: VENIO-C").click()
    before=json.loads(page.locator("#initial-config").text_content())
    # Move an endpoint of actual spatial routes, then inspect the persisted data.
    point=before["nodes"][6]["id"]
    x,y=center(n(point)); drag((x,y),(x-25,y+40))
    button("Сохранить").click()
    after=json.loads(page.locator("#initial-config").text_content())
    assert [r["meters"] for r in before["routes"]]==[r["meters"] for r in after["routes"]]
    node=next(v for v in after["nodes"] if v["id"]==point)
    assert node["y"]!=before["nodes"][6]["y"]
    for route in after["routes"]:
        if route["src"]==point: assert route["points"][0]==[node["x"],node["y"]]
        if route["dst"]==point: assert route["points"][-1]==[node["x"],node["y"]]
    # The same gesture is available on both other node types.
    quality=before["nodes"][9]["id"]
    x,y=center(n(quality));drag((x,y),(x-25,y+35))
    assert float(page.get_by_label("Y",exact=True).input_value())>before["nodes"][9]["y"]
    button("+ Буфер").click()
    buf=page.locator("[data-node]").last.get_attribute("data-node")
    old=n(buf).locator("..").get_attribute("transform")
    x,y=center(n(buf));drag((x,y),(x-20,y+40))
    assert n(buf).locator("..").get_attribute("transform")!=old
    assert not fail,fail
    page.get_by_role("link",name="К симуляции →").click()
    button("Запустить симуляцию").click()
    page.get_by_text("0 / 10",exact=True).wait_for()
    page.get_by_text("Заявки и ожидание по каждой перевозке").click()
    assert page.get_by_role("columnheader",name="Не назначено").is_visible()
    page.get_by_role("link",name="Стратегия оптимизации").click()
    button("Рассчитать варианты").click()
    page.get_by_role("heading",name="Результаты: больше выпуска").wait_for()
    card=page.locator(".opt-variant").first
    assert "1 шт." in card.locator(".opt-kpis").inner_text()
    card.get_by_text("Подробности: расчёт и контрольные прогоны").click()
    assert "1141,91" in card.inner_text()
    assert "Длительность операций не меняется" in card.inner_text()
    assert "Только изменение партий: 0 шт." in card.inner_text()
    if SHOTS:
        card.screenshot(path=str(Path(SHOTS)/"dt4-card.png"))
    shot(page,"dt4-improvement.png")
    card.get_by_role("button",name="Сравнить с базовым сценарием").click()
    page.get_by_role("heading",name="Сравнение с базовым сценарием").wait_for()
    assert page.get_by_text("Вариант пока не сохранён",exact=False).is_visible()
    button("Назад к стратегии оптимизации").click()
    page.get_by_role("heading",name="Результаты: больше выпуска").wait_for()
    page.get_by_label("Что оптимизировать").select_option("time")
    page.get_by_role("heading",name="Результаты: короче время прохождения").wait_for()
    assert page.get_by_text("В базе нет среднего ВПП",exact=False).is_visible()
    page.get_by_label("Что оптимизировать").select_option("output")
    page.get_by_role("heading",name="Результаты: больше выпуска").wait_for()
    page.get_by_text("Не увеличивать число ресурсов").click()
    button("Рассчитать варианты").click()
    assert page.get_by_text("В проверенных вариантах цель не улучшилась",exact=False).is_visible()
    assert page.get_by_text("Вне ограничений",exact=True).count()>0
    page.get_by_role("link",name="Мои модели",exact=False).click()
    button("Шаблон: упаковочная линия").click()
    page.get_by_role("link",name="К симуляции →").click()
    button("Запустить симуляцию").click()
    page.get_by_text("5 / 5",exact=True).wait_for()
    page.get_by_role("link",name="Стратегия оптимизации").click()
    button("Рассчитать варианты").click()
    assert page.get_by_text("В проверенных вариантах цель не улучшилась",exact=False).is_visible()
    page.get_by_label("Что оптимизировать").select_option("time")
    page.get_by_role("heading",name="Результаты: короче время прохождения").wait_for()
    assert page.get_by_text("В проверенных вариантах цель не улучшилась",exact=False).is_visible()
    page.get_by_text("Что замерить на операциях").click()
    assert page.get_by_text("Замерьте цикл с конкретным способом работы",exact=False).first.is_visible()
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.set_viewport_size({"width":1440,"height":1080})
    page.get_by_role("link",name="Мои модели",exact=False).click()
    button("Шаблон: упаковочная линия").click()
    flow_cfg=json.loads(page.locator("#initial-config").text_content())
    first_id,second_id=[f["id"] for f in flow_cfg["flows"][:2]]
    button("Потоки и логистика").click()
    for fk in [first_id,second_id]:
        page.locator(f'button[data-act="remove-amount"][data-coll="flows"][data-row="{fk}"]').click()
    button("Проверить").click()
    assert page.locator(".focused-flow .repair-highlight").count()==1
    assert page.evaluate('document.activeElement.getAttribute("aria-label")')=="Добавить позицию: Состав партии"
    page.locator("[data-repair]").nth(1).click()
    assert page.locator(".focused-flow").get_by_role("heading",name="Подготовка → Упаковка").is_visible()
    shot(page,"dt41-repair.png")
    button("Сохранить").click()
    page.get_by_role("link",name="К симуляции →").click()
    page.get_by_label("Продолжительность, с").fill("200")
    page.get_by_label("План выпуска, шт.").fill("4")
    button("Запустить симуляцию").click()
    assert "repair=1" in page.url
    assert page.locator(".focused-flow").get_by_role("heading",name="Склад → Подготовка").is_visible()
    assert "horizon=200&target=4" in page.get_by_role("link",name="К симуляции →").get_attribute("href")
    button("Процесс").click()
    button("Настроить расстояния").click()
    assert page.get_by_text("Расстояния перевозок").is_visible()
    page.get_by_label("Учитывать расположение и ход логиста").check()
    assert page.get_by_label("Способ расчёта расстояния").input_value()=="coordinates"
    assert page.get_by_label("Единиц схемы на 1 метр").input_value()=="12"
    assert not fail,fail
    print("BROWSER: verified release, optimizer, individual error navigation and coordinate mode controls.")
