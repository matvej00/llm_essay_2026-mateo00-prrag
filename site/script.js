'use strict';
const d=window.RESEARCH; const $=id=>document.getElementById(id);
const pct=x=>x==null?'—':(100*x).toFixed(1)+'%'; const pp=x=>(100*x).toFixed(1)+' п.п.';
function el(tag,text,cls){const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node;}
let page=0; const pageSize=10;
const kinds={format:'Нарушение формата',wrong_code:'Другой код',multiple_codes:'Несколько кодов',empty:'Пустой ответ',other:'Прочие'};
function init(){
 if(!d){$('status').textContent='Данные не загружены. Запустите experiments.analyze.';return;}
 $('status').textContent=d.complete?'Полный эксперимент завершён.':'Предварительная выборка: выводы не окончательные. '+d.n+' из 1200 ответов.';
 $('count').textContent=d.n+' / 1200';$('cases').textContent=d.cases;$('accuracy').textContent=pct(d.accuracy);
 for(const c of d.conditions){const row=el('div',null,'bar');const track=el('div',null,'track');const fill=el('div',null,'fill'+(c.position==='middle'?' middle':''));fill.style.width=(100*(c.accuracy??0))+'%';track.append(fill);row.append(el('span',c.label),track,el('span',pct(c.accuracy)+' · '+c.n));$('bars').append(row);const opt=el('option',c.label);opt.value=c.id;$('condition').append(opt);}
 for(const [key,label] of [['short','Короткий'],['long','Длинный'],['delta','Разница разрывов']]){const e=d.effects[key];$('effects').append(el('p',label+': '+(e?pp(e.effect)+' (95% ДИ: '+pp(e.ci[0])+' … '+pp(e.ci[1])+', n='+e.n+')':'нет парных данных')));}
 const long=d.effects.long,short=d.effects.short,delta=d.effects.delta;
 if(d.complete){$('conclusion').textContent='H1: '+(short.effect>0&&long.effect>0?'наблюдаемое направление соответствует гипотезе в обоих размерах.':'наблюдаемое направление не соответствует гипотезе в обоих размерах.')+' H2: '+(delta.effect>0?'наблюдаемый разрыв вырос.':'наблюдаемый разрыв не вырос.')+' Интервалы показывают неопределённость; это описательный результат.';}else{$('conclusion').textContent='Для итоговой интерпретации нужны все 1200 ответов.';}
 for(const cat of [...new Set(d.examples.map(e=>e.category))].sort()){const opt=el('option',cat);opt.value=cat;$('category').append(opt);}
 for(const id of ['condition','category','outcome'])$(id).addEventListener('change',()=>{page=0;render();});
 $('prev').addEventListener('click',()=>{page--;render();});$('next').addEventListener('click',()=>{page++;render();});render();
}
function render(){const cond=$('condition').value,cat=$('category').value,out=$('outcome').value;
 const base=d.examples.filter(e=>(!cond||e.condition===cond)&&(!cat||e.category===cat));
 const counts={};for(const e of base)if(!e.score)counts[e.kind]=(counts[e.kind]||0)+1;
 $('error-summary').textContent='Ошибки в выбранных условиях и категориях: '+(Object.entries(counts).map(([k,v])=>kinds[k]+': '+v).join(' · ')||'нет зарегистрированных');
 const rows=base.filter(e=>!out||(out==='error'?!e.score:e.kind===out));const pages=Math.max(1,Math.ceil(rows.length/pageSize));page=Math.max(0,Math.min(page,pages-1));$('filtered').textContent='Найдено ответов: '+rows.length;$('examples').replaceChildren();
 for(const e of rows.slice(page*pageSize,(page+1)*pageSize)){const box=el('article',null,'example');box.append(el('strong',e.case_id+' · '+d.conditions.find(c=>c.id===e.condition).label+' · '+e.category),el('p',e.question),el('p','Эталон: '+e.expected),el('p','Ответ: '+JSON.stringify(e.answer)),el('p',e.reason,e.score?'ok':'bad'),el('p','Токены запроса: '+(e.tokens??'—')+' · Время: '+(e.latency_ms??'—')+' мс'));const details=el('details');details.append(el('summary','Полный промпт'),el('pre',e.prompt));box.append(details);$('examples').append(box);}
 $('page').textContent=(page+1)+' / '+pages;$('prev').disabled=page===0;$('next').disabled=page>=pages-1;
}init();
