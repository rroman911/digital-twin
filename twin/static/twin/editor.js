"use strict";
const cfg=JSON.parse(document.getElementById("initial-config").textContent);
for(const k of ["nodes","flows","materials","resources","routes"]) cfg[k]??=[];
// Old VENIO-C copies gave the inspected product the same name as the inspection step.
const legacyVenioProduct=cfg.materials.find(m=>m.id==="m10"&&m.name==="Контроль качества");
if(legacyVenioProduct&&cfg.nodes.some(n=>n.id==="n10"&&n.kind==="quality"&&n.name==="РМ10 · Контроль качества"&&n.outputs?.m10)
   &&cfg.nodes.some(n=>n.id==="C"&&n.kind==="sink"&&n.inputs?.m10)){
 legacyVenioProduct.name="Готовое изделие после ОТК";
}
const root=document.querySelector("#editor-root");
const diagrams=window.diagramNavigation;
const form=document.querySelector("#editor-form");
const labels={source:"Источник",operation:"Операция",buffer:"Буфер",quality:"ОТК",sink:"Получатель"};
const kinds={worker:"Сотрудник",machine:"Оборудование",transport:"Транспорт"};
const origins={synthetic:"Синтетические",normative:"Нормативные",actual:"Фактические",mixed:"Смешанные"};
let current=cfg.nodes[0]?.id,tab="graph",serial=0,dirty=form.dataset.dirty==="1";
let connecting=null, activeFlow=null, gesture=null, pan=null, skipClick=0, graphNote="";
const W=46,H=25,PORT=47,PORT_Y=-24;
const e=v=>String(v??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
const id=prefix=>{let k;do{k=prefix+(Date.now().toString(36))+((++serial).toString(36))}while(Object.values(cfg).some(a=>Array.isArray(a)&&a.some(x=>x.id===k)));return k};
const get=(coll,key)=>coll==="cfg"?cfg:cfg[coll]?.find(x=>x.id===key);
const attrs=(coll,row,key)=>'data-coll="'+e(coll)+'" data-row="'+e(row?.id)+'" data-key="'+e(key)+'"';
const opt=(k,v,sel)=>'<option value="'+e(k)+'"'+(String(k)===String(sel)?' selected':'')+'>'+e(v)+'</option>';
const options=(a,v)=>a.map(x=>opt(x.id,x.name||x.id,v)).join("");
const input=(c,r,k,title,kind="text",step="1")=>'<label>'+e(title)+'<input type="'+kind+'" '+attrs(c,r,k)+' value="'+e(r[k])+'" '+(kind==="number"?'step="'+step+'" min="0"':"")+'></label>';
const choose=(c,r,k,title,op)=>'<label>'+e(title)+'<select '+attrs(c,r,k)+'>'+op+'</select></label>';
const button=(act,body,more="",css="")=>'<button type="button" class="'+css+'" data-act="'+act+'" '+more+'>'+body+'</button>';
const remove=(c,r)=>button("remove","Удалить",'data-coll="'+e(c)+'" data-row="'+e(r.id)+'"',"subtle-red");
const section=(title,body)=>'<div class="edit-group"><h3>'+title+'</h3>'+body+'</div>';
const cards=(title,description,create,rows)=>'<div class="edit-list"><div class="section-flex"><div><h2>'+title+'</h2><p class="muted">'+description+'</p></div>'+create+'</div>'+rows+'</div>';
function mark(message="Есть несохранённые изменения."){
 dirty=true;document.getElementById("editor-message").textContent=message;
}
function mapEditor(c,row,k,title,items,zero=false){
 const vals=row[k]||{};
 const entries=Object.entries(vals).map(([m,q])=>'<div class="amount-row"><span>'+e(items.find(a=>a.id===m)?.name||m)+'</span><input aria-label="'+e(title+' '+(items.find(a=>a.id===m)?.name||m))+'" type="number" min="'+(zero?"0":"1")+'" step="1" value="'+e(q)+'" '+attrs(c,row,k)+' data-map="'+e(m)+'">'+button("remove-amount","×",'aria-label="Убрать позицию" '+attrs(c,row,k)+' data-map="'+e(m)+'"')+'</div>').join("");
 const choices=items.filter(x=>!(x.id in vals));
 return '<div class="quantity" '+attrs(c,row,k)+'><b>'+e(title)+'</b>'+entries+
 (choices.length?'<div class="actions amount-add"><select aria-label="Добавить позицию: '+e(title)+'">'+options(choices,"")+'</select>'+button("amount","＋",attrs(c,row,k))+'</div>':'<small class="muted">'+(entries?'':'Нет позиций. Добавьте их в соответствующей вкладке.')+'</small>')+'</div>';
}
const chooseNode=(r,k,title,c="flows")=>choose(c,r,k,title,opt("","Выберите узел",r[k])+options(cfg.nodes,r[k]));
const coord=v=>Math.max(0,Number(v)||0);
const pt=n=>({x:coord(n.x),y:coord(n.y)});
const usesCoordinates=()=>cfg.spatial && cfg.distance_mode==="coordinates";
const formatter=new Intl.NumberFormat("ru-RU",{maximumFractionDigits:2});
function distance(src,dst,point){
 const a=point?.id===src?point:get("nodes",src), b=point?.id===dst?point:get("nodes",dst), scale=cfg.units_per_meter;
 if(!a||!b || !Number.isFinite(scale) || scale<.01 || scale>10000 ||
    ![a.x,a.y,b.x,b.y].every(x=>Number.isFinite(x)&&x>=0&&x<=10000))return null;
 return Math.hypot(a.x-b.x,a.y-b.y)/scale;
}
function flowDistance(f){
 if(!f.resource)return "Без перевозки: расстояние не влияет на время передачи.";
 const meters=distance(f.src,f.dst), r=get("resources",f.resource);
 if(meters===null)return "Укажите узлы и корректный масштаб, чтобы рассчитать расстояние.";
 const seconds=r?.speed>0?meters/r.speed:null;
 return "С грузом: "+formatter.format(meters)+" м"+(seconds===null?"":" · "+formatter.format(seconds)+" с в движении")+
        ". Холостой подход, погрузка и разгрузка рассчитываются отдельно.";
}
function placementMode(){
 if(!cfg.spatial)return "Расстояния выключены: координаты только для схемы.";
 if(!usesCoordinates())return "Заданные маршруты: перестановка не меняет метраж. Чтобы пересчитывать его, выберите «По координатам узлов».";
 return "По координатам: перестановка меняет пробег и время движения логиста. Сохраните и запустите расчёт заново.";
}
function placementDistances(id,point){
 if(!usesCoordinates()||!id)return "";
 const linked=cfg.flows.filter(f=>f.resource&&(f.src===id||f.dst===id));
 const values=linked.slice(0,3).map(f=>{
  const meters=distance(f.src,f.dst,point);
  if(meters===null)return "";
  const r=get("resources",f.resource);
  const seconds=r?.speed>0?" / "+formatter.format(meters/r.speed)+" с":"";
  return (get("nodes",f.src)?.name||f.src)+" → "+(get("nodes",f.dst)?.name||f.dst)+": "+formatter.format(meters)+" м"+seconds;
 }).filter(Boolean);
 return values.length?"С грузом: "+values.join("; ")+(linked.length>3?" и ещё "+(linked.length-3)+".":"."):"";
}
function refreshPlacement(point){
 const dest=document.getElementById("placement-distances");
 if(dest)dest.textContent=placementDistances(point?.id||current,point);
}
function refreshDistances(){
 for(const out of root.querySelectorAll("[data-flow-distance]")){
  const f=get("flows",out.dataset.flowDistance);
  if(f)out.textContent=flowDistance(f);
 }
}

function edgePath(a,b){
 const {x,y}=pt(a), {x:xx,y:yy}=pt(b), dx=xx-x,dy=yy-y;
 if(!dx&&!dy) return "";
 const k=Math.min(dx?(W+1)/Math.abs(dx):Infinity,dy?(H+1)/Math.abs(dy):Infinity,.46);
 const j=Math.min(dx?(W+2)/Math.abs(dx):Infinity,dy?(H+2)/Math.abs(dy):Infinity,.46);
 return "M"+(x+k*dx)+","+(y+k*dy)+" L"+(xx-j*dx)+","+(yy-j*dy);
}
function nodeBody(n){
 const head=n.name||n.id, short=head.length>17?head.slice(0,16)+"…":head, p=pt(n);
 const port=n.kind==="sink"?"":'<g class="port" data-port="'+e(n.id)+'" tabindex="0" role="button" aria-label="Начать связь из '+e(head)+'" transform="translate('+PORT+','+PORT_Y+')"><circle r="9"/><path d="M-3,0 H3 M0,-3 V3"/><title>Протяните к другому узлу</title></g>';
 return '<g data-position="'+e(n.id)+'" transform="translate('+p.x+','+p.y+')"><g tabindex="0" role="button" aria-label="'+e(head)+'" data-node="'+e(n.id)+'" class="graph-node '+(n.id===current?"current ":"")+(n.id===connecting?"link-source":"")+'"><rect x="-46" y="-25" width="92" height="51" rx="8"/><text x="0" y="-4" text-anchor="middle" class="node-type">'+e(labels[n.kind])+'</text><text x="0" y="13" text-anchor="middle">'+e(short)+'</text><title>'+e(head)+'</title></g>'+port+'</g>';
}
function svg(){
 if(!cfg.nodes.length) return '<div class="graph-empty"><b>Пустая схема</b><p>Добавьте источник, операцию и получателя. Затем задайте материалы и соедините узлы потоками.</p></div>';
 const hi=(arr,k,base)=>Math.max(base,...arr.map(n=>coord(n[k])));
 const maxX=hi(cfg.nodes,"x",510)+160,maxY=hi(cfg.nodes,"y",250)+75;
 const arcs=cfg.flows.map(f=>{const a=get("nodes",f.src), b=get("nodes",f.dst);if(!a||!b)return "";
  const d=edgePath(a,b), label=a.name+" → "+b.name;
  const detail=usesCoordinates()?label+". "+flowDistance(f):label;
  return '<g class="flow-edge" tabindex="0" role="button" data-edge="'+e(f.id)+'" aria-label="Настроить поток '+e(label)+'"><path class="edge-hit" d="'+d+'"/><path class="edge" d="'+d+'" marker-end="url(#arrow)"/><title>'+e(detail)+'</title></g>';
 }).join("");
 return '<svg class="graph-svg'+(connecting?" connecting":"")+'" viewBox="-78 -42 '+maxX+' '+maxY+'" aria-label="Технологическая схема"><defs><marker id="arrow" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="8" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="#406693"/></marker><marker id="draft-arrow" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="8" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="#245fe8"/></marker></defs>'+arcs+'<path class="edge-draft" marker-end="url(#draft-arrow)" hidden/>'+cfg.nodes.map(nodeBody).join("")+'</svg>';
}
function setPoint(n,x,y){
 n.x=x;n.y=y;
 for(const r of cfg.routes){
  if(r.points?.length&&r.src===n.id)r.points[0]=[x,y];
  if(r.points?.length&&r.dst===n.id)r.points[r.points.length-1]=[x,y];
 }
}
function graphMessage(value){
 graphNote=value;
 const dest=document.getElementById("graph-status");
 if(dest)dest.textContent=value;
}
function startLink(k){
 const n=get("nodes",k);
 if(n?.kind==="sink"){graphMessage("Из получателя нельзя провести исходящую связь.");return}
 connecting=connecting===k?null:k;
 graphNote=connecting?"Теперь выберите узел, куда передаётся материал. Esc — отмена.":"Связь отменена.";
 render();
 if(connecting){
  const found=[...root.querySelectorAll("[data-node]")].find(x=>x.dataset.node===k);
  found?.focus({preventScroll:true});
 }
}
function openFlow(id){
 connecting=null;activeFlow=id;tab="flows";
 render();
 const panel=document.querySelector(".focused-flow");
 panel?.scrollIntoView({block:"nearest"});
 panel?.focus({preventScroll:true});
}
function finishLink(a,b){
 const from=get("nodes",a), to=get("nodes",b);
 if(!from||!to||a===b||from.kind==="sink"){
  graphMessage(a===b?"Нельзя соединить узел с самим собой.":"Укажите другой узел назначения.");
  return false;
 }
 const existing=cfg.flows.find(f=>f.src===a&&f.dst===b);
 if(existing){openFlow(existing.id);return true;}
 const potential=new Set([...Object.keys(from.outputs||{}),...Object.keys(from.stock||{})]);
 if(from.refill?.material)potential.add(from.refill.material);
 for(const f of cfg.flows)if(f.dst===a)for(const m of Object.keys(f.items||{}))potential.add(m);
 const compatible=[...potential].filter(k=>k in (to.inputs||{}));
 const candidates=compatible.length?compatible:to.kind==="buffer"?[...potential]:[];
 const flow={id:id("f"),src:a,dst:b,seconds:0,resource:"",items:candidates.length===1?{[candidates[0]]:1}:{}};
 cfg.flows.push(flow);mark("Поток добавлен. Проверьте состав партии.");
 openFlow(flow.id);return true;
}
function qualitySettings(n){
 const legacy=n.reject>0;
 const rule=legacy
  ?'<p class="muted">Старое правило: брак каждый '+e(n.reject)+'-й цикл. Пустое поле оставляет его в силе, введённый процент заменяет его. Введите 0, чтобы отключить брак.</p>'
  :'';
 return '<div class="edit-group"><h3>Контроль качества</h3>'+
  '<label>Доля брака, %<input type="number" min="0" max="100" step="any" inputmode="decimal" '+attrs("nodes",n,"reject_pct")+
  ' value="'+e(n.reject_pct??(legacy?"":0))+'" aria-describedby="quality-rate-help"></label>'+
  '<p class="muted" id="quality-rate-help">Доля проверенных изделий, которые ОТК спишет. Например, при 10% из 20 проверенных изделий одного вида два не пойдут дальше. Расчёт накопительный, без случайности; число списаний округляется вниз.</p>'+rule+'</div>';
}
function graph(){
 const n=get("nodes",current);
 const toolbox=Object.entries(labels).map(([k,v])=>button("node","+ "+v,'data-kind="'+k+'"')).join("");
 let edit='<div class="muted">Выберите узел на схеме.</div>';
 if(n){
  edit='<div class="section-flex"><b>'+e(labels[n.kind])+'</b>'+remove("nodes",n)+'</div>'+input("nodes",n,"name","Название")+
  '<div class="fields">'+input("nodes",n,"x","X","number","any")+input("nodes",n,"y","Y","number","any")+'</div>'+
  ((n.kind==="operation"||n.kind==="quality")?
   '<div class="fields">'+input("nodes",n,"seconds","Длительность, с","number")+input("nodes",n,"extra","Затраты за цикл, ₽","number","any")+'</div>'+
   '<label>Норматив цикла, с<input type="number" min="0.01" max="86400" step="any" inputmode="decimal" '+attrs("nodes",n,"norm_seconds")+
   ' value="'+e(n.norm_seconds??"")+'" aria-describedby="cycle-norm-help"></label>'+
   '<p class="muted" id="cycle-norm-help">Необязательно. Введите норму обработки на один цикл по техкарте или замерам. Она нужна для подсветки и не меняет заданную длительность операции или время ожидания.</p>'+
   (n.kind==="quality"?qualitySettings(n):""):"")+
  (["operation","quality","sink"].includes(n.kind)?mapEditor("nodes",n,"inputs","Вход / приёмка за цикл",cfg.materials):"")+
  (["operation","quality"].includes(n.kind)?mapEditor("nodes",n,"outputs","Выход за цикл",cfg.materials)+mapEditor("nodes",n,"uses","Ресурсы на цикл",cfg.resources.filter(r=>r.kind!=="transport")):"");
 }
 const tools='<div class="graph-actions">'+button("distances","Настроить расстояния")+(n?button("show-inspector","Свойства узла ↓","","mobile-only"):"")+
 (n&&n.kind!=="sink"?button("connect",connecting===n.id?"Отменить связь":"Связать с узлом",'data-row="'+e(n.id)+'" aria-pressed="'+(connecting===n.id)+'"'):"")+
 (connecting&&connecting!==n?.id?button("cancel-link","Отменить связь"):"")+'</div>';
 return '<div class="constructor"><aside class="tools">'+toolbox+'</aside><section class="canvas" data-map-navigation="editor"><div class="canvas-title"><b>Технологическая схема</b><small>Потяните узел за карточку. Для стрелки потяните синий «＋» к другому узлу. '+(usesCoordinates()?'Перемещение меняет расстояния перевозок. ':'')+'</small><small class="map-mobile-hint">Для прокрутки тяните за пустое место. Для связи можно нажать «Связать с узлом» и коснуться второй карточки.</small>'+tools+'<small>'+e(placementMode())+'</small><small id="graph-status" role="status">'+e(graphNote)+'</small></div>'+(cfg.nodes.length&&diagrams?diagrams.markup:"")+'<div id="diagram" class="map-viewport" tabindex="0" role="region" aria-label="Прокрутка технологической схемы">'+svg()+'</div><div class="graph-pick"><label>Выбрать узел<select id="pick-node">'+opt("","—",current)+options(cfg.nodes,current)+'</select></label><small class="muted" id="placement-distances">'+e(placementDistances(current))+'</small></div></section><aside class="inspector" tabindex="-1"><h3>Свойства элемента</h3>'+edit+'</aside></div>';
}
function materials(){
 const initial=new Set(), produced=new Map(), accepted=new Set(), used=new Set();
 for(const n of cfg.nodes){
  for(const m of Object.keys(n.stock||{}))initial.add(m);
  if(n.refill?.material)initial.add(n.refill.material);
  for(const [m,q] of Object.entries(n.outputs||{})){
   if(!(Number(q)>0))continue;
   if(!produced.has(m))produced.set(m,[]);
   produced.get(m).push(n);
  }
  for(const m of Object.keys(n.inputs||{})){
   used.add(m);
   if(n.kind==="sink")accepted.add(m);
  }
 }
 for(const f of cfg.flows)for(const m of Object.keys(f.items||{}))used.add(m);
 const groups={initial:[],output:[],unassigned:[]};
 for(const r of cfg.materials){
  const supplied=initial.has(r.id), makers=produced.get(r.id)||[];
  const label=makers.length?(accepted.has(r.id)?"Готовая продукция":"Промежуточная деталь"):"";
  const where=makers.length?"Выпуск: "+makers.map(n=>n.name||n.id).join(", "):"";
  const cost=supplied?input("materials",r,"cost","Стоимость единицы входного запаса, ₽","number","any"):
   (Number(r.cost)>0?input("materials",r,"cost","Ранее заданная стоимость, ₽ (сейчас не применяется)","number","any"):"");
  const hint=!supplied&&!makers.length?(used.has(r.id)?"Позиция используется, но пока не поступает из запаса, пополнения или выхода операции.":"Позиция пока не используется. Чтобы учитывать её закупку, добавьте запас или пополнение."):"";
  const note=[label,where,hint].filter(Boolean).join(" · ");
  const details=note?'<p class="muted">'+e(note)+'</p>':"";
  const fields='<div class="fields">'+input("materials",r,"name","Название")+cost+'</div>';
  groups[supplied?"initial":makers.length?"output":"unassigned"].push(section(e(r.name),fields+details+remove("materials",r)));
 }
 const header=(name,rows,description="")=>rows.length?'<h3 class="material-section-title">'+e(name)+'</h3>'+(description?'<p class="muted">'+e(description)+'</p>':"")+rows.join(""):"";
 return cards("Материалы","Здесь то, что движется по процессу, а не сами операции. Настройки контроля качества находятся на вкладке «Процесс», в узле «ОТК».",button("material","＋ Материал","",'primary'),
 header("Входной запас и пополнения",groups.initial,"Эта стоимость относится только к исходным и пополняемым запасам. Ноль означает, что стоимость закупки не учитывается.")+header("Выпуск операций",groups.output,"Промежуточные детали и готовые изделия наследуют стоимость израсходованных входов. Затраты на операции считаются отдельно.")+header("Без источника или выхода",groups.unassigned));
}
function resources(){
 return cards("Ресурсы","Общий ресурс можно назначить нескольким операциям. Они не смогут превышать доступное количество.",button("resource","＋ Ресурс","",'primary'),
 cfg.resources.map(r=>section(e(r.name),'<div class="fields">'+input("resources",r,"name","Название")+choose("resources",r,"kind","Тип",Object.entries(kinds).map(([k,v])=>opt(k,v,r.kind)).join(""))+
 input("resources",r,"qty","Доступно, ед.","number")+input("resources",r,"rate","Стоимость единицы в час, ₽","number","any")+"</div>"+
 (r.kind==="transport"?'<div class="fields">'+chooseNode(r,"start","Начальная точка","resources")+input("resources",r,"speed","Скорость, м/с","number","any")+input("resources",r,"load","Погрузка, с","number")+input("resources",r,"unload","Разгрузка, с","number")+"</div>":"")+remove("resources",r))).join(""));
}
function stocks(){
 return cards("Запасы и вместимость","0 в поле вместимости означает отсутствие лимита. Пополнение настраивается у источника.","",
 cfg.nodes.map(r=>section(e(r.name),input("nodes",r,"capacity","Вместимость, ед.","number")+mapEditor("nodes",r,"stock","Начальный запас",cfg.materials,true)+
 (r.kind==="source"?'<label class="inline"><input type="checkbox" '+attrs("nodes",r,"refill")+' '+(r.refill?"checked":"")+'>Пополнять автоматически</label>'+
 (r.refill?'<div class="fields">'+
  '<label>Материал<select '+attrs("nodes",r,"refill")+" data-sub=\"material\">"+opt("","—",r.refill.material)+options(cfg.materials,r.refill.material)+'</select></label>'+
  ["threshold","qty","seconds"].map((k,i)=>'<label>'+["Порог","Количество","Задержка, с"][i]+'<input '+attrs("nodes",r,"refill")+' data-sub="'+k+'" type="number" min="0" value="'+e(r.refill[k])+'"></label>').join("")+'</div>':""):""))).join(""));
}
function flows(){
 const fs=cfg.flows.map(r=>{
  const main=r.id===activeFlow;
  return '<div class="edit-group'+(main?' focused-flow':'')+'"'+(main?' tabindex="-1"':'')+'><h3>'+e((get("nodes",r.src)?.name||"Источник")+" → "+(get("nodes",r.dst)?.name||"Получатель"))+'</h3>'+
  (main?'<p role="status" class="muted">Проверьте материал и количество в партии. Это правило, по которому модель будет передавать груз.</p>'+button("back-graph","← К схеме"):'')+
  '<div class="fields">'+chooseNode(r,"src","Откуда")+chooseNode(r,"dst","Куда")+
  choose("flows",r,"resource","Ресурс",opt("","Прямая передача",r.resource)+options(cfg.resources.filter(x=>x.kind==="transport"),r.resource))+
  (!(cfg.spatial&&r.resource)?input("flows",r,"seconds","Фиксированная задержка, с","number"):"")+'</div>'+
  (usesCoordinates()?'<p class="muted" data-flow-distance="'+e(r.id)+'">'+e(flowDistance(r))+'</p>':"")+mapEditor("flows",r,"items","Состав партии",cfg.materials)+remove("flows",r)+'</div>';
 }).join("");
 const rs=cfg.routes.map(r=>section(e((get("nodes",r.src)?.name||"Начало")+" → "+(get("nodes",r.dst)?.name||"Конец")),
 '<div class="fields">'+chooseNode(r,"src","Начало","routes")+chooseNode(r,"dst","Конец","routes")+input("routes",r,"meters","Длина, м","number","any")+
 '<label>Координаты маршрута (x,y через ;)<input '+attrs("routes",r,"points")+' value="'+e((r.points||[]).map(p=>p.join(",")).join("; "))+'"></label></div>'+remove("routes",r))).join("");
 const geo='<div class="edit-group" id="distance-settings"><h3>Расстояния перевозок</h3><label class="inline"><input type="checkbox" '+attrs("cfg",cfg,"spatial")+(cfg.spatial?" checked":"")+'> Учитывать расположение и ход логиста</label>'+
 (cfg.spatial?'<div class="fields">'+choose("cfg",cfg,"distance_mode","Способ расчёта расстояния",
  opt("coordinates","По координатам узлов",cfg.distance_mode||"manual")+opt("manual","По заданным маршрутам",cfg.distance_mode||"manual"))+
  (usesCoordinates()?input("cfg",cfg,"units_per_meter","Единиц схемы на 1 метр","number","any"):"")+'</div>'+
  (usesCoordinates()?'<p class="muted">Расстояния считаются по прямой по X и Y с этим масштабом. Для проходов вокруг стен и оборудования выберите заданные маршруты. Транспорт и скорость задаются в «Ресурсах».</p>':'<p class="muted">По введённым длинам. Перемещение узла меняет вид маршрута, но не введённую длину.</p>'):
  '<p class="muted">Включите, чтобы для потоков с транспортом рассчитывать гружёный и холостой ход. Потоки без транспорта передаются по заданной задержке.</p>')+'</div>';
 return geo+cards("Материальные потоки","Одна связь передаёт партию указанного состава. Для переноса укажите ресурс типа «Транспорт».",button("flow","＋ Поток","",'primary'),fs)+
 (cfg.spatial&&!usesCoordinates()?cards("Маршруты","Настройте ломаные и длины для перемещений между точками, включая подходы после разгрузки.",button("route","＋ Маршрут",attrs("cfg",cfg,"manualRoutes")),rs):"");
}
function finance(){
 return cards("Финансы и происхождение данных","Стоимость ресурсов задаётся на вкладке «Ресурсы», цена входного запаса — в «Материалах».","",
 '<div class="fields">'+input("cfg",cfg,"fixed","Постоянные затраты за смену, ₽","number","any")+input("cfg",cfg,"price","Цена продажи изделия, ₽","number","any")+
 choose("cfg",cfg,"origin","Тип исходных данных",Object.entries(origins).map(([k,v])=>opt(k,v,cfg.origin)).join(""))+
 input("cfg",cfg,"default_horizon","Стандартный горизонт, с","number")+input("cfg",cfg,"default_target","Стандартный план, шт.","number")+"</div>");
}
const renderer={graph,materials,resources,stocks,flows,finance};
function render(){
 for(const b of document.querySelectorAll(".tab")){b.classList.toggle("selected",b.dataset.tab===tab);b.setAttribute("aria-pressed",b.dataset.tab===tab)}
 diagrams?.remember("editor");
 root.innerHTML=renderer[tab]();
 if(tab==="graph")diagrams?.mount(root.querySelector("[data-map-navigation]"));
}
function select(k){ current=k;render(); }
function revealCurrent(){
 const node=[...root.querySelectorAll("[data-node]")].find(x=>x.dataset.node===current);
 diagrams?.showEditorNode(node);
}
function update(evn){
 const el=evn.target,d=el.dataset;
 if(!d.coll||!d.key||!["INPUT","SELECT"].includes(el.tagName))return;
 const row=get(d.coll,d.row);if(!row)return;
 let v=el.type==="checkbox"?el.checked:el.type==="number"?(el.value===""?null:Number(el.value)):el.value;
 if(d.sub){row[d.key]??={};row[d.key][d.sub]=v}
 else if(d.map){row[d.key]??={};row[d.key][d.map]=v}
 else if(d.key==="points"){row.points=String(v).split(";").map(s=>s.trim().split(",").map(x=>x.trim()===""?null:Number(x)))}
 else if(d.key==="refill"){row.refill=v?{material:cfg.materials[0]?.id||"",threshold:0,qty:1,seconds:10}:null}
 else if(d.coll==="nodes"&&["reject_pct","norm_seconds"].includes(d.key)&&v===null){delete row[d.key]}
 else row[d.key]=(d.coll==="materials"&&d.key==="cost"&&v===null)?0:v;
 if(d.coll==="cfg" && d.key==="spatial" && v && !cfg.distance_mode){
  cfg.distance_mode=cfg.routes.length?"manual":"coordinates";
 }
 if(usesCoordinates() && cfg.units_per_meter===undefined)cfg.units_per_meter=12;
 if(d.coll==="routes"&&["src","dst"].includes(d.key)){
  const a=get("nodes",row.src),b=get("nodes",row.dst);if(a&&b)row.points=[[a.x,a.y],[b.x,b.y]];
 }
 if(d.coll==="nodes"&&["x","y"].includes(d.key))setPoint(row,row.x,row.y);
 mark();
 if(evn.type==="change" && (el.type==="checkbox"||el.tagName==="SELECT")) render();
 else if(tab==="graph"&&["name","x","y"].includes(d.key)){document.getElementById("diagram").innerHTML=svg();refreshPlacement();}
 else if(tab==="flows"&&d.key==="units_per_meter") refreshDistances();
}
root.addEventListener("input",evn=>{if(evn.target.type!=="checkbox"&&evn.target.tagName!=="SELECT")update(evn)});
root.addEventListener("change",evn=>{if(evn.target.id==="pick-node"){if(evn.target.value){chooseNodeOnGraph(evn.target.value);revealCurrent()}return}if(evn.target.type==="checkbox"||evn.target.tagName==="SELECT")update(evn)});
function chooseNodeOnGraph(k){
 if(connecting){finishLink(connecting,k);return;}
 select(k);
}
root.addEventListener("keydown",evn=>{
 if(evn.key==="Escape"&&connecting){connecting=null;graphNote="Связь отменена.";render();return;}
 const port=evn.target.closest("[data-port]"),edge=evn.target.closest("[data-edge]"),n=evn.target.closest("[data-node]");
 if(["Enter"," "].includes(evn.key)){
  if(port){evn.preventDefault();startLink(port.dataset.port);}
  else if(edge){evn.preventDefault();openFlow(edge.dataset.edge);}
  else if(n){evn.preventDefault();chooseNodeOnGraph(n.dataset.node);}
  return;
 }
 const dirs={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,-10],ArrowDown:[0,10]};
 if(n&&evn.key in dirs){
  evn.preventDefault();
  const id=n.dataset.node,node=get("nodes",id), [dx,dy]=dirs[evn.key];
  const clamp=x=>Math.min(10000,Math.max(0,x));
  current=id;setPoint(node,clamp(coord(node.x)+dx),clamp(coord(node.y)+dy));mark();render();
  [...root.querySelectorAll("[data-node]")].find(v=>v.dataset.node===id)?.focus({preventScroll:true});
 }
});
root.addEventListener("click",evn=>{
 const port=evn.target.closest("[data-port]"),edge=evn.target.closest("[data-edge]"),node=evn.target.closest("[data-node]");
 if(port||edge||node){
  if(Date.now()<skipClick && evn.detail!==0)return;
  if(port)startLink(port.dataset.port);
  else if(edge)openFlow(edge.dataset.edge);
  else chooseNodeOnGraph(node.dataset.node);
  return;
 }
 const btn=evn.target.closest("[data-act]");if(!btn)return;
 const d=btn.dataset, r=get(d.coll,d.row);
 switch(d.act){
 case "distances":{
  tab="flows";activeFlow=null;connecting=null;render();
  const panel=document.getElementById("distance-settings");
  panel?.scrollIntoView({block:"nearest"});
  panel?.querySelector("input")?.focus({preventScroll:true});
  return;
 }
 case "show-inspector":{
  const pane=root.querySelector(".inspector");
  pane?.scrollIntoView({block:"start"});pane?.focus({preventScroll:true});return;
 }
 case "connect":startLink(d.row);return;
 case "cancel-link":connecting=null;graphNote="Связь отменена.";render();return;
 case "back-graph":tab="graph";activeFlow=null;render();return;
 case "node":{
  const k=d.kind,i=cfg.nodes.length;
  const n={id:id("n"),name:labels[k]+" "+(i+1),kind:k,x:90+(i%6)*150,y:80+Math.floor(i/6)*115,seconds:30,capacity:0,stock:{},inputs:{},outputs:{},uses:{},extra:0,reject:0};
  cfg.nodes.push(n);current=n.id;connecting=null;graphNote="";break;
 }
 case "material":cfg.materials.push({id:id("m"),name:"Материал "+(cfg.materials.length+1),cost:0});break;
 case "resource":cfg.resources.push({id:id("r"),name:"Ресурс "+(cfg.resources.length+1),kind:"machine",qty:1,rate:0,start:"",speed:1,load:0,unload:0});break;
 case "flow":cfg.flows.push({id:id("f"),src:cfg.nodes[0]?.id||"",dst:cfg.nodes[1]?.id||"",seconds:0,resource:"",items:{}});break;
 case "route":cfg.routes.push({id:id("p"),src:"",dst:"",meters:null,points:[]});break;
 case "amount":{
  const k=btn.parentElement.querySelector("select").value;
  r[d.key]??={};r[d.key][k]=1;break;
 }
 case "remove-amount":delete r[d.key][d.map];break;
 case "remove":
  if(!confirm("Удалить элемент из этого сценария?"))return;
  cfg[d.coll]=cfg[d.coll].filter(x=>x.id!==d.row);
  if(d.coll==="nodes"){
   cfg.flows=cfg.flows.filter(x=>x.src!==d.row&&x.dst!==d.row);cfg.routes=cfg.routes.filter(x=>x.src!==d.row&&x.dst!==d.row);current=cfg.nodes[0]?.id;connecting=null;graphNote="";
   for(const resource of cfg.resources)if(resource.start===d.row)resource.start="";
  }
  if(d.coll==="materials"){
   for(const n of cfg.nodes){
    for(const k of ["stock","inputs","outputs"])if(n[k])delete n[k][d.row];
    if(n.refill?.material===d.row)n.refill=null;
   }
   for(const f of cfg.flows)delete f.items[d.row];
  }
  if(d.coll==="resources"){
   for(const n of cfg.nodes)if(n.uses)delete n.uses[d.row];
   for(const f of cfg.flows)if(f.resource===d.row)f.resource="";
  }
  break;
 }
 mark();render();
 if(d.act==="node")revealCurrent();
});
function svgPoint(event,canvas){
 const pm=canvas.getScreenCTM();
 if(!pm)return null;
 return new DOMPoint(event.clientX,event.clientY).matrixTransform(pm.inverse());
}
function targetAt(pos,excluded){
 return [...cfg.nodes].reverse().find(x=>x.id!==excluded&&Math.abs(coord(x.x)-pos.x)<=W&&Math.abs(coord(x.y)-pos.y)<=H);
}
function sketch(canvas,p){
 const from=get("nodes",gesture.id), a=gesture.mode==="move"?{x:gesture.x,y:gesture.y}:pt(from);
 if(gesture.mode==="link"){
  const to=targetAt(p,gesture.id), end=to?pt(to):p;
  const draft=canvas.querySelector(".edge-draft");
  draft.removeAttribute("hidden");
  draft.setAttribute("d","M"+(a.x+PORT)+","+(a.y+PORT_Y)+" L"+end.x+","+end.y);
  for(const n of canvas.querySelectorAll("[data-node]"))n.classList.toggle("link-target",n.dataset.node===to?.id);
 }else{
  const group=[...canvas.querySelectorAll("[data-position]")].find(x=>x.dataset.position===gesture.id);
  group?.setAttribute("transform","translate("+a.x+","+a.y+")");
  for(const edge of canvas.querySelectorAll("[data-edge]")){
   const f=get("flows",edge.dataset.edge);
   if(f.src!==gesture.id&&f.dst!==gesture.id)continue;
   const d=edgePath(f.src===gesture.id?a:get("nodes",f.src),f.dst===gesture.id?a:get("nodes",f.dst));
   for(const path of edge.querySelectorAll("path"))path.setAttribute("d",d);
  }
  refreshPlacement({id:gesture.id,x:a.x,y:a.y});
  if(current===gesture.id){
   const x=root.querySelector('input[data-key="x"]'),y=root.querySelector('input[data-key="y"]');
   if(x&&y){x.value=gesture.x;y.value=gesture.y;}
  }
 }
}
root.addEventListener("pointerdown",event=>{
 if(gesture||pan||event.button!==0||event.isPrimary===false)return;
 const port=event.target.closest("[data-port]"), hit=event.target.closest("[data-node]");
 const canvas=event.target.closest(".graph-svg"), id=port?.dataset.port||hit?.dataset.node;
 if(!canvas)return;
 if(!id){
  if(event.pointerType==="touch"){
   const viewport=canvas.closest(".map-viewport");
   if(viewport && (viewport.scrollWidth>viewport.clientWidth||viewport.scrollHeight>viewport.clientHeight)){
    pan={pointer:event.pointerId,viewport,canvas,sx:event.clientX,sy:event.clientY,
         left:viewport.scrollLeft,top:viewport.scrollTop,moved:false};
   }
  }
  return;
 }
 if(!port&&connecting)return;
 const initial=svgPoint(event,canvas);
 if(!initial)return;
 const n=get("nodes",id);
 gesture={pointer:event.pointerId,id,canvas,mode:port?"link":"move",moved:false,
  x:coord(n.x),y:coord(n.y),sx:event.clientX,sy:event.clientY,dx:coord(n.x)-initial.x,dy:coord(n.y)-initial.y};
 canvas.setPointerCapture(event.pointerId);
 event.preventDefault();
});
root.addEventListener("pointermove",event=>{
 if(pan?.pointer===event.pointerId){
  const dx=event.clientX-pan.sx,dy=event.clientY-pan.sy;
  if(!pan.moved&&Math.hypot(dx,dy)<6)return;
  pan.moved=true;
  pan.viewport.scrollLeft=pan.left-dx;
  pan.viewport.scrollTop=pan.top-dy;
  return;
 }
 if(!gesture||gesture.pointer!==event.pointerId)return;
 const g=gesture,p=svgPoint(event,g.canvas);
 if(!p)return;
 if(!g.moved&&Math.hypot(event.clientX-g.sx,event.clientY-g.sy)<4)return;
 g.moved=true;
 g.canvas.classList.toggle("dragging",g.mode==="move");g.canvas.classList.toggle("connecting",g.mode==="link");
 const box=g.canvas.viewBox.baseVal;
 const cap=(n,lim)=>Math.max(0,Math.min(10000,lim,Math.round(n*10)/10));
 g.x=cap(p.x+g.dx,box.x+box.width-W-12);
 g.y=cap(p.y+g.dy,box.y+box.height-H-12);
 sketch(g.canvas,p);
});
function endGesture(event,cancelled=false){
 if(pan?.pointer===event.pointerId){
  if(pan.moved)skipClick=Date.now()+250;
  pan=null;diagrams?.remember("editor");return;
 }
 if(!gesture||gesture.pointer!==event.pointerId)return;
 const g=gesture,p=svgPoint(event,g.canvas);
 gesture=null;skipClick=Date.now()+250;
 if(g.canvas.hasPointerCapture(event.pointerId))g.canvas.releasePointerCapture(event.pointerId);
 if(cancelled){render();return;}
 if(g.mode==="link"){
  if(!g.moved){startLink(g.id);return;}
  const hit=p?targetAt(p,g.id):null;
  if(hit&&finishLink(g.id,hit.id))return;
  graphNote="Стрелка не добавлена. Отпустите её на карточке другого узла.";
  render();return;
 }
 if(g.moved){
  const n=get("nodes",g.id);setPoint(n,g.x,g.y);
  graphNote="Координаты обновлены. Сохраните изменения.";
  mark("Узел перемещён.");
 }
 select(g.id);
}
root.addEventListener("pointerup",event=>endGesture(event));
root.addEventListener("pointercancel",event=>endGesture(event,true));
root.addEventListener("lostpointercapture",event=>endGesture(event,true));
document.querySelector(".tabs").addEventListener("click",evn=>{const b=evn.target.closest("[data-tab]");if(b){tab=b.dataset.tab;connecting=null;render()}});
document.getElementById("choose").addEventListener("change",evn=>{if(evn.target.value&&(!dirty||confirm("Несохранённые изменения будут потеряны. Продолжить?")))location.href=evn.target.value});
form.addEventListener("submit",()=>{document.getElementById("config").value=JSON.stringify(cfg);dirty=false});
window.addEventListener("beforeunload",evn=>{if(dirty){evn.preventDefault();evn.returnValue=""}});
function repair(issue){
 if(!issue?.tab || !Object.hasOwn(renderer,issue.tab))return;
 tab=issue.tab;connecting=null;activeFlow=null;
 if(issue.collection==="nodes"&&get("nodes",issue.uid))current=issue.uid;
 if(issue.collection==="flows"&&get("flows",issue.uid))activeFlow=issue.uid;
 render();
 const fields=[...root.querySelectorAll("[data-coll][data-key]")].filter(el=>
  el.dataset.coll===issue.collection&&el.dataset.key===issue.field&&el.dataset.row===(issue.uid||""));
 const field=fields.find(el=>el.matches("input,select")||el.dataset.key==="manualRoutes")||fields.find(el=>el.matches(".quantity"))?.querySelector("select");
 const panel=field?.closest(".quantity,.edit-group,.inspector")||
  fields[0]?.closest(".quantity,.edit-group,.inspector")||
  (activeFlow?root.querySelector(".focused-flow"):null)||
  (issue.collection==="nodes"&&tab==="graph"?root.querySelector(".inspector"):null)||
  (issue.collection==="cfg"&&tab==="flows"?root.querySelector("#distance-settings"):null)||
  root.querySelector(".edit-list,.canvas");
 if(panel){
  panel.classList.add("repair-highlight");
  const dest=field||panel;
  if(!field&&!dest.hasAttribute("tabindex"))dest.tabIndex=-1;
  dest.scrollIntoView({block:"center"});dest.focus({preventScroll:true});
 }
}
const repairIssues=JSON.parse(document.getElementById("repair-issues").textContent);
const firstRepair=JSON.parse(document.getElementById("repair-focus").textContent);
document.querySelectorAll("[data-repair]").forEach(b=>b.addEventListener("click",()=>repair(repairIssues[+b.dataset.repair])));
if(firstRepair)repair(firstRepair);else render();
