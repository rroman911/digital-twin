"use strict";
const read=id=>JSON.parse(document.getElementById(id).textContent);
const trace=read("trace-data");
const line=document.getElementById("trace-line"), range=document.getElementById("trace-range");
const prev=document.getElementById("prev"),next=document.getElementById("next");
let i=0;
function show(){
 const row=trace[i];
 range.value=i;
 document.getElementById("trace-count").textContent=trace.length?`${i+1} / ${trace.length}`:"0 / 0";
 line.textContent=row?`${row.t} с · ${row.kind}. ${row.detail}`:"Нет событий.";
 prev.disabled=i<=0; next.disabled=i>=trace.length-1;
}
range.min=0;range.max=Math.max(0,trace.length-1);
range.oninput=()=>{i=Number(range.value);show()};
prev.onclick=()=>{i=Math.max(0,i-1);show()};
next.onclick=()=>{i=Math.min(trace.length-1,i+1);show()};
show();
function rows(){
 const val=document.getElementById("trace-filter").value.toLowerCase();
 const arr=trace.filter(x=>[x.kind,x.detail,x.t].join(" ").toLowerCase().includes(val));
 const fragment=document.createDocumentFragment();
 for(const x of arr){
  const tr=document.createElement("tr");for(const v of [x.t,x.kind,x.detail]){const td=document.createElement("td");td.textContent=v;tr.append(td)}fragment.append(tr);
 }
 document.getElementById("trace-body").replaceChildren(fragment);
}
document.getElementById("trace-filter").addEventListener("input",rows);
const traceDetails=document.getElementById("trace-details");
document.getElementById("journal-jump").addEventListener("click",()=>{traceDetails.open=true});
traceDetails.addEventListener("toggle",evn=>{if(evn.target.open)rows()});
const a=read("acceptances"), chart=document.getElementById("chart"), meta=document.getElementById("chart-data");
const t=Number(meta.dataset.horizon), target=Number(meta.dataset.target), yMax=Math.max(target,a.length,1);
const px=n=>56+552*n/t, py=n=>193-161*n/yMax;
function add(tag,attrs,txt){
 const item=document.createElementNS("http://www.w3.org/2000/svg",tag);
 for(const [k,v] of Object.entries(attrs))item.setAttribute(k,v);
 if(txt!==undefined)item.textContent=txt;
 chart.append(item);
}
for(let j=0;j<=4;j++){
 const y=py(yMax*j/4), x=px(t*j/4);
 add("line",{x1:56,x2:608,y1:y,y2:y,class:"grid-line"});
 add("text",{x:51,y:y+4,"text-anchor":"end"},(yMax*j/4).toLocaleString("ru-RU"));
 add("text",{x,y:215,"text-anchor":"middle"},Math.round(t*j/4)+" с");
}
add("line",{x1:56,x2:608,y1:py(target),y2:py(target),class:"target-line"});
let d=`M ${px(0)} ${py(0)}`;
a.forEach((v,j)=>{d+=` H ${px(v)} V ${py(j+1)}`});
d+=` H ${px(t)}`;
add("path",{d,class:"chart-line"});
