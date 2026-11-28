'use strict';
const d=window.RESEARCH,$=id=>document.getElementById(id);
const nf=new Intl.NumberFormat('ru',{maximumFractionDigits:2});
const pct=x=>(100*x).toFixed(1).replace('.',',')+'%';
const sg=x=>(x>0?'+':x<0?'−':'')+nf.format(Math.abs(100*x));
const POS={start:'начало',middle:'середина',end:'конец'},SIZE={11:'Короткий реестр, 11 записей',81:'Длинный реестр, 81 запись'};
const PAGE=5;let page=0;
function el(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
function place(e){const m=e.prompt&&e.prompt.split('РЕЕСТР:\n')[1];if(!m)return '';const L=m.split('\n\nВОПРОС:')[0].split('\n'),i=L.findIndex(x=>x.includes('код '+e.expected+'.'));return i<0?'':`. Запись №${i+1} из ${L.length}`;}
function init(){
 if(!d){$('meta').textContent='Данные не загружены: запустите experiments.analyze.';return;}
 $('meta').textContent=`${d.n} ответов · ${d.cases} заданий · общая точность ${pct(d.accuracy)}`;
 const axis=el('div',null,'axis');axis.append(el('span'),el('span'),el('span'));
 axis.children[1].append(el('span','80%'),el('span','100%'));$('bars').append(axis);
 for(const size of [11,81]){
  const g=el('div',null,'grp');g.append(el('h3',SIZE[size]));
  for(const c of d.conditions.filter(c=>c.records===size)){
   const errs=Object.values(c.errors).reduce((a,b)=>a+b,0);
   const row=el('div',null,'bar'),track=el('div',null,'track'),fill=el('div',null,'fill'+(c.position==='middle'?' middle':''));
   fill.style.width=Math.max(0,(c.accuracy-.8)/.2*100)+'%';track.append(fill);
   const val=el('span',pct(c.accuracy)+' ','val');val.append(el('small','ошибок: '+errs));
   row.append(el('span',POS[c.position]),track,val);g.append(row);
  }
  $('bars').append(g);
 }
 for(const c of d.conditions){const o=el('option',c.label);o.value=c.id;$('condition').append(o);}
 for(const [k,label] of [['short','Разрыв, короткий реестр'],['long','Разрыв, длинный реестр'],['delta','Разница разрывов']]){
  const e=d.effects[k],s=el('div',null,'stat');
  s.append(el('strong',sg(e.effect)+' п. п.'),el('span',label),el('small',`ДИ от ${sg(e.ci[0])} до ${sg(e.ci[1])}`));$('effects').append(s);
 }
 for(const id of ['condition','outcome'])$(id).addEventListener('change',()=>{page=0;render();});
 $('prev').addEventListener('click',()=>{page--;render();});$('next').addEventListener('click',()=>{page++;render();});
 render();
}
function render(){
 const cond=$('condition').value,out=$('outcome').value;
 const rows=d.examples.filter(e=>(!cond||e.condition===cond)&&(!out||(out==='ok')===!!e.score));
 const pages=Math.max(1,Math.ceil(rows.length/PAGE));page=Math.max(0,Math.min(page,pages-1));
 $('filtered').textContent='Найдено: '+rows.length;$('examples').replaceChildren();
 for(const e of rows.slice(page*PAGE,(page+1)*PAGE)){
  const lab=d.conditions.find(c=>c.id===e.condition).label,box=el('article',null,'example');
  box.append(el('strong',`${e.case_id} · ${lab} · ${e.category}`),
   el('p',`Эталон ${e.expected}, ответ ${JSON.stringify(e.answer)}`),
   el('p',e.reason+place(e),e.score?'ok':'bad'));
  if(e.prompt){const det=el('details');det.append(el('summary','Промпт'),el('pre',e.prompt));box.append(det);}
  $('examples').append(box);
 }
 $('page').textContent=(page+1)+' / '+pages;$('prev').disabled=page===0;$('next').disabled=page>=pages-1;
}
init();
