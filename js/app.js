
(function(){
"use strict";

/* ===================== DADOS FICTÍCIOS ===================== */
const DAY=86400000;
const today=new Date(); today.setHours(0,0,0,0);
const addDays=n=>new Date(today.getTime()+n*DAY);
const fmt=d=>d.toLocaleDateString('pt-BR');
const diff=d=>Math.round((d-today)/DAY);
const $=s=>document.querySelector(s);
const $$=s=>[...document.querySelectorAll(s)];
const plural=(n,a,b)=>n+' '+(n===1?a:b);
const WARN_DAYS=30;

const WORKER_REQS=[
  {key:'nr35',name:'NR-35',desc:'Treinamento de trabalho em altura'},
  {key:'hab',name:'Certificação/Habilitação',desc:'Habilitação para montagem de esquadrias e vidros'},
  {key:'aso',name:'ASO',desc:'Atestado de Saúde Ocupacional'}
];
const FRONT_REQS=[
  {key:'art',name:'ART',desc:'Anotação de Responsabilidade Técnica'},
  {key:'apr',name:'APR',desc:'Análise Preliminar de Risco'},
  {key:'pt',name:'PT',desc:'Permissão de Trabalho'},
  {key:'resgate',name:'Plano de Resgate',desc:'Resgate em altura'},
  {key:'anc',name:'Sistema de Ancoragem',desc:'Pontos de ancoragem inspecionados'}
];

const WORKERS=[
  {id:'carlos',name:'Carlos Mendes',reg:'MAT-20418',role:'Montador de fachadas',company:'Vidraça Norte Engenharia',
   docs:{nr35:{ref:'NR35-0412',expires:addDays(240)},hab:{ref:'HAB-1187',expires:addDays(300)},aso:{ref:'ASO-8821',expires:addDays(160)}}},
  {id:'marina',name:'Marina Souza',reg:'MAT-20431',role:'Técnica de montagem',company:'Vidraça Norte Engenharia',
   docs:{nr35:{ref:'NR35-0377',expires:addDays(180)},hab:{ref:'HAB-1093',expires:addDays(400)},aso:{ref:'ASO-7710',expires:addDays(-20)}}},
  {id:'paulo',name:'Paulo Lima',reg:'MAT-30207',role:'Auxiliar de montagem',company:'Estrutura Sul Serviços',
   docs:{nr35:null,hab:{ref:'HAB-1250',expires:addDays(210)},aso:{ref:'ASO-9034',expires:addDays(90)}}},
  {id:'ana',name:'Ana Beatriz Costa',reg:'MAT-20399',role:'Encarregada de montagem',company:'Vidraça Norte Engenharia',
   docs:{nr35:{ref:'NR35-0291',expires:addDays(120)},hab:{ref:'HAB-0988',expires:addDays(330)},aso:{ref:'ASO-8105',expires:addDays(12)}}}
];

const ACTIVITIES=[
  {id:'a1',name:'Substituição de peles de vidro',front:'Torre B — Fachada norte',
   worker:['nr35','hab','aso'],frontReq:['art','apr','pt','resgate','anc'],
   docs:{
     art:{ref:'ART-55012',expires:addDays(90)},
     apr:{ref:'APR emitida hoje',expires:null,validity:'Válida no turno'},
     pt:{ref:'PT do turno de hoje',expires:null,validity:'Válida no turno'},
     resgate:{ref:'Plano rev. 03 aprovado',expires:null,validity:'Sem vencimento'},
     anc:{ref:'Laudo de inspeção',expires:addDays(45)}
   }},
  {id:'a2',name:'Substituição de peles de vidro',front:'Torre C — Fachada sul',
   worker:['nr35','hab','aso'],frontReq:['art','apr','pt','resgate','anc'],
   docs:{
     art:{ref:'ART-55013',expires:addDays(90)},
     apr:{ref:'APR emitida hoje',expires:null,validity:'Válida no turno'},
     pt:null,
     resgate:null,
     anc:{ref:'Laudo de inspeção',expires:addDays(45)}
   }},
  {id:'a3',name:'Inspeção visual de fachada em solo',front:'Torre B — Fachada norte',
   worker:['aso'],frontReq:['apr'],
   docs:{apr:{ref:'APR emitida hoje',expires:null,validity:'Válida no turno'}}}
];

/* ===================== MOTOR DE VERIFICAÇÃO ===================== */
function evalDoc(doc){
  if(!doc) return {s:'absent',label:'Ausente',validity:'—',ref:'Nenhum registro'};
  if(!doc.expires) return {s:'ok',label:'Atendido',validity:doc.validity||'Sem vencimento',ref:doc.ref};
  const d=diff(doc.expires);
  if(d<0) return {s:'expired',label:'Vencido',validity:'Venceu em '+fmt(doc.expires)+' (há '+plural(-d,'dia','dias')+')',ref:doc.ref,days:d,date:fmt(doc.expires)};
  if(d<=WARN_DAYS) return {s:'expiring',label:d===0?'Vence hoje':'Vence em '+plural(d,'dia','dias'),validity:'Até '+fmt(doc.expires),ref:doc.ref,days:d,date:fmt(doc.expires)};
  return {s:'ok',label:'Atendido',validity:'Até '+fmt(doc.expires),ref:doc.ref,days:d,date:fmt(doc.expires)};
}

function evaluate(w,a){
  const items=[];
  a.worker.forEach(k=>{const r=WORKER_REQS.find(x=>x.key===k);items.push({group:'w',...r,...evalDoc(w.docs[k])});});
  a.frontReq.forEach(k=>{const r=FRONT_REQS.find(x=>x.key===k);items.push({group:'f',...r,...evalDoc(a.docs[k])});});
  const blockers=items.filter(i=>i.s==='absent'||i.s==='expired');
  const alerts=items.filter(i=>i.s==='expiring');
  const met=items.length-blockers.length;
  return {items,blockers,alerts,met,total:items.length,apto:blockers.length===0};
}
const pendLabel=i=>i.name+' — '+(i.s==='absent'?'AUSENTE':'VENCIDO');

/* ===================== HISTÓRICO ===================== */
const KEY='integra-demo-history-v1';
let memHist=null;
function makeSeed(){
  const t=n=>{const d=new Date();d.setMinutes(d.getMinutes()-n);return d.getTime();};
  const A='Substituição de peles de vidro', F='Torre B — Fachada norte';
  return [
    {ts:t(95),src:'portaria',w:'Ana Beatriz Costa',reg:'MAT-20399',company:'Vidraça Norte Engenharia',act:A,front:F,apto:true,pend:[],alerts:['ASO'],alertDet:['ASO — vence em 12 dias ('+fmt(addDays(12))+')']},
    {ts:t(140),src:'portaria',w:'Paulo Lima',reg:'MAT-30207',company:'Estrutura Sul Serviços',act:A,front:F,apto:false,pend:['NR-35 — AUSENTE'],alerts:[],alertDet:[]},
    {ts:t(210),src:'sst',w:'Carlos Mendes',reg:'MAT-20418',company:'Vidraça Norte Engenharia',act:A,front:F,apto:true,pend:[],alerts:[],alertDet:[]}
  ];
}
function loadHist(){
  try{const raw=localStorage.getItem(KEY);if(raw!==null)return JSON.parse(raw);}catch(e){if(memHist)return memHist;}
  if(memHist)return memHist;
  const seed=makeSeed();saveHist(seed);return seed;
}
function saveHist(h){memHist=h;try{localStorage.setItem(KEY,JSON.stringify(h));}catch(e){}}
const timeOf=ts=>new Date(ts).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
const isToday=ts=>{const d=new Date(ts);d.setHours(0,0,0,0);return d.getTime()===today.getTime();};

/* ===================== ÍCONES ===================== */
const IC={
  ok:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  bad:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  warn:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4l9 16H3L12 4z"/><path d="M12 10v4M12 17.2v.1"/></svg>',
  absent:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M6 18L18 6"/></svg>',
  clock:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  bigOk:'<svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  bigBad:'<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  shield:'<svg width="54" height="54" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6l8-3z"/><path d="M8.5 12l2.5 2.5 4.5-5"/></svg>'
};
function badge(i){
  if(i.s==='ok') return '<span class="badge b-ok">'+IC.ok+'Atendido</span>';
  if(i.s==='expiring') return '<span class="badge b-warn">'+IC.warn+i.label+'</span>';
  return '<span class="badge b-bad">'+IC.bad+i.label+'</span>';
}
const initials=n=>n.split(' ').filter((_,i,a)=>i===0||i===a.length-1).map(p=>p[0]).join('');

/* ===================== NAVEGAÇÃO ===================== */
function show(view){
  ['dash','verify','requests','history'].forEach(v=>{$('#view-'+v).hidden=(v!==view);});
  $$('.nav a[data-view]').forEach(b=>{if(b.dataset.view===view)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
  if(view==='dash')renderDash();
  if(view==='history')renderHist();
  if(view==='requests')renderRequests();
  window.scrollTo(0,0);
}
$$('.nav a[data-view]').forEach(b=>b.addEventListener('click',e=>{e.preventDefault();show(b.dataset.view);}));
$$('[data-go]').forEach(b=>b.addEventListener('click',e=>{e.preventDefault();show(b.dataset.go);}));
function enter(mode){
  $('#login').hidden=true;
  $('#app').hidden=(mode!=='sst');
  $('#portaria').hidden=(mode!=='portaria');
  try{history.replaceState(null,'','#'+mode);}catch(e){}
  if(mode==='sst'){show('dash');}else{pNew();pClock();}
}
function logout(){
  $('#app').hidden=true;$('#portaria').hidden=true;$('#login').hidden=false;
  try{history.replaceState(null,'',location.pathname+location.search);}catch(e){}
  window.scrollTo(0,0);
}
$('#btn-login').addEventListener('click',()=>enter('sst'));
$('#btn-login-p').addEventListener('click',()=>enter('portaria'));

/* ===================== PAINEL ===================== */
function renderDash(){
  $('#today-label').textContent=today.toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long',year:'numeric'});
  const h=loadHist().filter(x=>isToday(x.ts));
  const attention=[];
  WORKERS.forEach(w=>WORKER_REQS.forEach(r=>{const e=evalDoc(w.docs[r.key]);if(e.s!=='ok')attention.push({w,r,e});}));
  $('#stats').innerHTML=
    '<div class="stat"><b>'+WORKERS.length+'</b><span>Trabalhadores cadastrados</span></div>'+
    '<div class="stat"><b>'+h.length+'</b><span>Verificações hoje</span></div>'+
    '<div class="stat s-ok"><b>'+h.filter(x=>x.apto).length+'</b><span>Aptos hoje</span></div>'+
    '<div class="stat s-bad"><b>'+h.filter(x=>!x.apto).length+'</b><span>Não aptos hoje</span></div>'+
    '<div class="stat"><b>'+loadReq().length+'</b><span>Solicitações abertas</span></div>';
  $('#attention').innerHTML=attention.map((x,i)=>
    '<li><button data-w="'+x.w.id+'"><div><b>'+x.w.name+'</b><small>'+x.r.name+' — '+x.e.validity+'</small></div>'+(findReq('w:'+x.w.id+':'+x.r.key)?reqBadge(findReq('w:'+x.w.id+':'+x.r.key)):badge({s:x.e.s,label:x.e.label}))+'</button></li>').join('')
    ||'<li class="empty">Nenhum documento exige atenção.</li>';
  $$('#attention button').forEach(b=>b.addEventListener('click',()=>{sel.w=b.dataset.w;show('verify');renderPickers();resetResult();}));
  const recent=loadHist().slice().sort((a,b)=>b.ts-a.ts).slice(0,5);
  $('#recent').innerHTML=recent.map(x=>
    '<li><div class="li"><div><b>'+x.w+'</b><small>'+x.front+' — '+timeOf(x.ts)+'</small></div>'+
    (x.apto?'<span class="badge b-ok">'+IC.ok+'APTO</span>':'<span class="badge b-bad">'+IC.bad+'NÃO APTO</span>')+'</div></li>').join('')
    ||'<li class="empty">Nenhuma verificação ainda. Inicie uma nova verificação.</li>';
}

/* ===================== SOLICITAÇÕES ===================== */
const RKEY='integra-demo-requests-v1';
let memReq=null;
function loadReq(){
  try{const raw=localStorage.getItem(RKEY);if(raw!==null)return JSON.parse(raw);}catch(e){}
  return memReq||[];
}
function saveReq(r){memReq=r;try{localStorage.setItem(RKEY,JSON.stringify(r));}catch(e){}}
const findReq=k=>loadReq().find(x=>x.k===k);
const cap=t=>t.charAt(0).toUpperCase()+t.slice(1);
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const dateOf=ts=>new Date(ts).toLocaleDateString('pt-BR');
function reqBadge(req){return '<span class="badge b-req">'+IC.clock+cap(req.type)+' solicitada</span>';}
function updateNavCount(){const n=loadReq().length;const p=$('#nav-count');p.textContent=n;p.hidden=(n===0);}
let cur=null; // verificação em exibição: {w,a,r,rows}
const reqKey=(it,w,a)=>it.group==='w'?'w:'+w.id+':'+it.key:'f:'+a.id+':'+it.key;
const reqKeyOf=it=>reqKey(it,cur.w,cur.a);

function paintRow(k){
  const it=cur.r.items[k], tr=cur.rows[k];
  const st=tr.querySelector('.st'), ac=tr.querySelector('.act');
  tr.classList.remove('s-ok','s-warn','s-bad','s-req');
  if(it.s==='ok'){tr.classList.add('s-ok');st.innerHTML=badge(it);ac.innerHTML='';return;}
  const req=findReq(reqKeyOf(it));
  if(req){
    tr.classList.add('s-req');
    st.innerHTML=reqBadge(req)+'<div class="rd" style="margin-top:3px">Situação: '+it.label.toLowerCase()+'</div>';
    ac.innerHTML='<span class="rd">Enviada às '+timeOf(req.ts)+'</span>';
    return;
  }
  tr.classList.add(it.s==='expiring'?'s-warn':'s-bad');
  st.innerHTML=badge(it);
  ac.innerHTML='<button class="btn mini" data-req="'+k+'">'+(it.s==='absent'?'Solicitar regularização':'Solicitar renovação')+'</button>';
}

function renderExtras(){
  if(!cur)return;
  const r=cur.r; let ex='';
  if(!r.apto){
    const done=r.blockers.filter(b=>findReq(reqKeyOf(b))).length;
    ex+='<div class="block-list"><span>Impedem a execução:</span><div class="chips">'+
      r.blockers.map(b=>'<span class="chip bad'+(findReq(reqKeyOf(b))?' sent':'')+'">'+pendLabel(b)+'</span>').join('')+'</div>'+
      (done?'<p class="note">'+(done===r.blockers.length?'Todas as pendências têm solicitação enviada. A atividade segue bloqueada até a regularização.':plural(done,'pendência tem','pendências têm')+' solicitação enviada.')+'</p>':'')+'</div>';
  }
  r.alerts.forEach(al=>{
    ex+='<div class="alert" role="alert">'+IC.warn.replace('width="16" height="16"','width="20" height="20"')+'<div><b>Documento próximo do vencimento</b>'+al.name+' vence '+(al.days===0?'hoje':'em '+plural(al.days,'dia','dias'))+' ('+al.date+'). '+(findReq(reqKeyOf(al))?'Renovação já solicitada.':'Programe a renovação para evitar bloqueio.')+'</div></div>';
  });
  $('#extras').innerHTML=ex;
}

/* --- janela de confirmação --- */
let mctx=null;
function openReqModal(k,trigger){
  const it=cur.r.items[k], w=cur.w, a=cur.a;
  const type=it.s==='absent'?'regularização':'renovação';
  const sit=it.s==='absent'?'AUSENTE':it.s==='expired'?'VENCIDO':'A VENCER';
  const to=it.group==='w'?'Gestão de pessoas — '+w.company:'Responsável técnico — '+a.front;
  mctx={k,it,type,sit,to,trigger};
  $('#m-title').textContent='Solicitar '+type;
  const rows=[
    it.group==='w'?['Trabalhador',w.name]:['Frente de serviço',a.front],
    ['Requisito',it.name+' — '+sit],
    ['Detalhe',it.s==='absent'?'Nenhum registro encontrado':it.validity],
    ['Atividade',a.name+' ('+a.front+')'],
    ['Encaminhar para',to]
  ];
  $('#m-dl').innerHTML=rows.map(x=>'<div><dt>'+x[0]+'</dt><dd>'+esc(x[1])+'</dd></div>').join('');
  $('#m-prio').value=(it.s==='expiring')?'Normal':'Alta';
  $('#m-note').value='';
  $('#modal').hidden=false;
  $('#m-ok').focus();
}
function closeModal(restoreFocus){
  $('#modal').hidden=true;
  if(restoreFocus&&mctx&&mctx.trigger&&document.contains(mctx.trigger))mctx.trigger.focus();
}
$('#m-cancel').addEventListener('click',()=>closeModal(true));
$('#modal').addEventListener('click',e=>{if(e.target===$('#modal'))closeModal(true);});
$('#modal').addEventListener('keydown',e=>{
  if(e.key==='Escape'){e.preventDefault();closeModal(true);return;}
  if(e.key==='Tab'){
    const f=[...$('#modal').querySelectorAll('button,select,input')];
    const first=f[0], last=f[f.length-1];
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
  }
});
$('#m-ok').addEventListener('click',()=>{
  if(!mctx||!cur)return;
  const {k,it,type,sit,to}=mctx;
  const key=reqKeyOf(it);
  if(!findReq(key)){
    const list=loadReq();
    list.push({id:Date.now(),ts:Date.now(),k:key,type,req:it.name,
      sit:sit+(it.s==='expiring'?' ('+it.label.toLowerCase()+')':''),
      scope:it.group==='w'?cur.w.name:cur.a.front,
      scopeKind:it.group==='w'?'Trabalhador':'Frente de serviço',
      to,prio:$('#m-prio').value,note:$('#m-note').value.trim()});
    saveReq(list);
  }
  closeModal(false);
  paintRow(k);renderExtras();updateNavCount();
  cur.rows[k].tabIndex=-1;cur.rows[k].focus();
  toast('Solicitação de '+type+' enviada','Encaminhada para '+to+'.');
});
$('#result').addEventListener('click',e=>{
  const b=e.target.closest('[data-req]');
  if(b&&cur)openReqModal(+b.dataset.req,b);
});

/* --- aviso --- */
let toastT=null;
function toast(title,text){
  const t=$('#toast');
  t.innerHTML='<span class="t-ic">'+IC.ok+'</span><div><b>'+title+'</b><span>'+esc(text)+'</span></div><button id="t-go">Ver pendências</button>';
  t.hidden=false;
  clearTimeout(toastT);toastT=setTimeout(()=>{t.hidden=true;},9000);
  $('#t-go').addEventListener('click',()=>{t.hidden=true;show('requests');});
}

/* --- tela de pendências --- */
function renderRequests(){
  const list=loadReq().slice().sort((a,b)=>b.ts-a.ts);
  const box=$('#reqs');
  if(!list.length){
    box.innerHTML='<div class="empty-state">'+IC.shield+'<b>Nenhuma solicitação aberta</b>Quando um requisito estiver vencido, ausente ou a vencer, solicite a regularização na Verificação de Segurança.<div style="margin-top:16px"><button class="btn" id="go-verify">Ir para a verificação</button></div></div>';
    $('#go-verify').addEventListener('click',()=>show('verify'));
    return;
  }
  box.innerHTML='<table><thead><tr><th>Solicitada</th><th>Referente a</th><th>Requisito</th><th>Situação</th><th>Encaminhada para</th><th>Prioridade</th><th>Status</th></tr></thead><tbody>'+
    list.map(x=>'<tr class="row s-req"><td>'+timeOf(x.ts)+'<div class="rd">'+dateOf(x.ts)+'</div></td>'+
      '<td><b>'+esc(x.scope)+'</b><div class="rd">'+x.scopeKind+'</div></td>'+
      '<td><b>'+esc(x.req)+'</b></td>'+
      '<td><span class="chip'+(x.sit.indexOf('A VENCER')===0?'" style="background:var(--warn-bg);border-color:var(--warn-line);color:var(--warn)':' bad')+'">'+esc(x.sit)+'</span></td>'+
      '<td>'+esc(x.to)+(x.note?'<div class="rd">'+esc(x.note)+'</div>':'')+'</td>'+
      '<td>'+x.prio+'</td><td>'+reqBadge(x)+'</td></tr>').join('')+'</tbody></table>';
}
$('#btn-clear-req').addEventListener('click',()=>{saveReq([]);updateNavCount();renderRequests();if(cur){cur.rows.forEach((_,i)=>paintRow(i));renderExtras();}});

/* ===================== VERIFICAÇÃO ===================== */
const sel={w:null,a:null};
let runId=0;

function renderPickers(){
  $('#workers').innerHTML=WORKERS.map(w=>
    '<button class="pick" data-id="'+w.id+'" aria-pressed="'+(sel.w===w.id)+'"><span class="av">'+initials(w.name)+'</span><span><b>'+w.name+'</b><small>'+w.role+'</small><small>'+w.company+'</small></span></button>').join('');
  $('#acts').innerHTML=ACTIVITIES.map(a=>
    '<button class="pick" data-id="'+a.id+'" aria-pressed="'+(sel.a===a.id)+'"><span><b>'+a.name+'</b><small>Frente de serviço: '+a.front+'</small></span></button>').join('');
  $$('#workers .pick').forEach(b=>b.addEventListener('click',()=>{sel.w=b.dataset.id;renderPickers();resetResult();}));
  $$('#acts .pick').forEach(b=>b.addEventListener('click',()=>{sel.a=b.dataset.id;renderPickers();resetResult();}));
  const a=ACTIVITIES.find(x=>x.id===sel.a);
  $('#req-prev').innerHTML=a?
    '<div class="req-prev"><p>Requisitos identificados para esta atividade</p>'+
    '<p style="margin:8px 0 4px"><b style="color:var(--text)">Trabalhador</b></p><div class="chips">'+a.worker.map(k=>'<span class="chip">'+WORKER_REQS.find(r=>r.key===k).name+'</span>').join('')+'</div>'+
    '<p style="margin:10px 0 4px"><b style="color:var(--text)">Frente de serviço</b></p><div class="chips">'+a.frontReq.map(k=>'<span class="chip">'+FRONT_REQS.find(r=>r.key===k).name+'</span>').join('')+'</div></div>':'';
  $('#btn-verify').disabled=!(sel.w&&sel.a);
}

function resetResult(){
  runId++;cur=null;
  $('#btn-verify').disabled=!(sel.w&&sel.a);
  $('#result').innerHTML='<div class="panel"><div class="empty-state">'+IC.shield+'<b>Nenhuma verificação em andamento</b>Escolha um trabalhador e uma atividade, depois clique em Verificar requisitos.</div></div>';
}

function rowHTML(i,idx){
  return '<tr class="row" data-i="'+idx+'"><td><div class="rq">'+i.name+'</div><div class="rd">'+i.desc+'</div></td><td>'+i.ref+'</td><td>'+i.validity+'</td><td class="st"><span class="badge b-pend"><span class="spin"></span>Verificando</span></td><td class="act"></td></tr>';
}

function runVerification(){
  const w=WORKERS.find(x=>x.id===sel.w), a=ACTIVITIES.find(x=>x.id===sel.a);
  if(!w||!a)return;
  const r=evaluate(w,a);
  const my=++runId;
  $('#btn-verify').disabled=true;

  // monta resultado com linhas "verificando"
  const wItems=r.items.filter(i=>i.group==='w'), fItems=r.items.filter(i=>i.group==='f');
  let idx=0;
  const body=
    '<tr class="grp"><th colspan="5">Trabalhador — '+w.name+'</th></tr>'+wItems.map(i=>rowHTML(i,idx++)).join('')+
    '<tr class="grp"><th colspan="5">Frente de serviço — '+a.front+'</th></tr>'+fItems.map(i=>rowHTML(i,idx++)).join('');
  $('#result').innerHTML=
    '<div id="verdict" class="verdict scanning" role="status" aria-live="polite"><div class="v-icon"><span class="spin" style="width:30px;height:30px;border-width:4px"></span></div><div><div class="v-word">Verificando requisitos…</div><div class="v-sub">Comparando documentos e qualificações com a atividade.</div></div><div></div></div>'+
    '<div id="extras"></div>'+
    '<div class="panel"><div class="panel-h"><h2>Requisitos da atividade</h2><span class="rd">'+r.total+' requisitos conferidos</span></div><div class="tbl-wrap"><table><thead><tr><th>Requisito</th><th>Registro</th><th>Validade</th><th>Status</th><th>Ação</th></tr></thead><tbody>'+body+'</tbody></table></div></div>';

  const reduce=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const step=reduce?0:110, start=reduce?0:250;
  const rows=$$('#result tr.row');
  cur={w,a,r,rows};

  r.items.forEach((it,k)=>{
    setTimeout(()=>{
      if(my!==runId)return;
      paintRow(k);
    },start+step*k);
  });

  setTimeout(()=>{
    if(my!==runId)return;
    const v=$('#verdict');
    v.className='verdict stamp '+(r.apto?'apto':'nao');
    v.innerHTML=
      '<div class="v-icon">'+(r.apto?IC.bigOk:IC.bigBad)+'</div>'+
      '<div><div class="v-word">'+(r.apto?'APTO':'NÃO APTO')+'</div><div class="v-sub">'+
        (r.apto?w.name+' pode executar '+a.name+'.':w.name+' não pode iniciar '+a.name+'.')+'</div></div>'+
      '<div class="v-meta"><strong>'+r.met+' de '+r.total+'</strong>requisitos atendidos<br>'+a.front+'<br>Verificado às '+timeOf(Date.now())+'</div>';
    renderExtras();
    recordCheck(w,a,r,'sst');
    $('#btn-verify').disabled=false;
  },start+step*r.items.length+120);
}
$('#btn-verify').addEventListener('click',runVerification);

/* ===================== HISTÓRICO (tela) ===================== */
function renderHist(){
  const h=loadHist().slice().sort((a,b)=>b.ts-a.ts);
  if(!h.length){$('#hist').innerHTML='<div class="empty">Nenhuma verificação registrada. Faça uma verificação para vê-la aqui.</div>';return;}
  $('#hist').innerHTML='<table><thead><tr><th>Hora</th><th>Trabalhador</th><th>Atividade</th><th>Resultado</th><th>Pendências e alertas</th></tr></thead><tbody>'+
    h.map(x=>'<tr class="row"><td>'+timeOf(x.ts)+'</td><td><b>'+x.w+'</b></td><td>'+x.act+'<div class="rd">'+x.front+'</div></td><td>'+
      (x.apto?'<span class="badge b-ok">'+IC.ok+'APTO</span>':'<span class="badge b-bad">'+IC.bad+'NÃO APTO</span>')+'</td><td>'+
      (x.pend.map(p=>'<span class="chip bad">'+p+'</span> ').join('')+x.alerts.map(p=>'<span class="chip" style="background:var(--warn-bg);border-color:var(--warn-line);color:var(--warn)">'+p+' a vencer</span> ').join('')||'<span class="rd">Sem pendências</span>')+
    '</td></tr>').join('')+'</tbody></table>';
}
$('#btn-clear').addEventListener('click',()=>{saveHist([]);renderHist();});

/* ===================== PORTARIA ===================== */
// Reaproveita evaluate(), evalDoc(), WORKERS, ACTIVITIES, histórico e solicitações do módulo SST.
const AREAS=[...new Set(ACTIVITIES.map(a=>a.front))];
const norm=t=>String(t).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const P={w:null,area:null,act:null,q:''};
let pRun=0;
const wByName=n=>WORKERS.find(w=>w.name===n);
const reduceMotion=()=>window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const resBadge=apto=>apto?'<span class="badge b-ok">'+IC.ok+'APTO</span>':'<span class="badge b-bad">'+IC.bad+'NÃO APTO</span>';
const tagBySt=st=>st==='AUSENTE'?'<span class="tag t-abs">'+IC.absent+'REQUISITO AUSENTE</span>':'<span class="tag t-bad">'+IC.clock+'DOCUMENTO VENCIDO</span>';
const tagFor=it=>tagBySt(it.s==='absent'?'AUSENTE':'VENCIDO');
const reqTag=q=>'<span class="tag t-req">'+IC.clock+(q.type==='renovação'?'RENOVAÇÃO':'REGULARIZAÇÃO')+' SOLICITADA</span>';
const bigIc=svg=>svg.replace('width="16" height="16"','width="26" height="26"');

function recordCheck(w,a,r,src){
  const h=loadHist();
  const rec={ts:Date.now(),src,w:w.name,reg:w.reg,company:w.company,act:a.name,front:a.front,apto:r.apto,
    pend:r.blockers.map(pendLabel),alerts:r.alerts.map(x=>x.name),
    alertDet:r.alerts.map(x=>x.name+' — '+x.label.toLowerCase()+' ('+x.date+')')};
  h.push(rec);saveHist(h);return rec;
}
function pClock(){$('#p-clock').textContent=new Date().toLocaleString('pt-BR',{weekday:'short',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});}
setInterval(pClock,20000);
function pView(v){['home','result','history'].forEach(n=>{$('#p-'+n).hidden=(n!==v);});}

function pRenderWorkers(){
  const q=norm(P.q.trim());
  const list=WORKERS.filter(w=>!q||norm(w.name).includes(q)||norm(w.reg).includes(q));
  const ck='<span class="pw-ck">'+IC.ok+'</span>';
  $('#p-workers').innerHTML=list.length?list.map(w=>
    '<button type="button" class="pw" data-id="'+w.id+'" aria-pressed="'+(P.w===w.id)+'"><span class="av">'+initials(w.name)+'</span><span class="pw-t"><b>'+w.name+'</b><small>Matrícula '+w.reg+'</small><small>'+w.company+'</small></span>'+ck+'</button>').join('')
    :'<p class="pempty">Nenhum trabalhador encontrado para “'+esc(P.q)+'”. Confira o nome ou a matrícula.</p>';
  const w=WORKERS.find(x=>x.id===P.w);
  $('#p-sel').innerHTML=w?'<span>Selecionado: <b>'+w.name+'</b> — '+w.reg+'</span><button type="button" id="p-unsel" class="ptb-link">Trocar</button>':'';
}
function pRenderAreas(){
  const ck='<span class="pw-ck">'+IC.ok+'</span>';
  $('#p-areas').innerHTML=AREAS.map((n,i)=>{
    const c=ACTIVITIES.filter(a=>a.front===n).length;
    return '<button type="button" class="pc" data-i="'+i+'" aria-pressed="'+(P.area===n)+'"><span class="pc-t"><b>'+n+'</b><small>'+plural(c,'atividade cadastrada','atividades cadastradas')+'</small></span>'+ck+'</button>';
  }).join('');
}
function pRenderActs(){
  if(!P.area){$('#p-acts').innerHTML='<p class="pempty">Escolha a área de destino para ver as atividades.</p>';return;}
  const ck='<span class="pw-ck">'+IC.ok+'</span>';
  const list=ACTIVITIES.filter(a=>a.front===P.area);
  $('#p-acts').innerHTML=list.map(a=>
    '<button type="button" class="pc" data-id="'+a.id+'" aria-pressed="'+(P.act===a.id)+'"><span class="pc-t"><b>'+a.name+'</b><small>Exige '+a.worker.length+' do trabalhador e '+a.frontReq.length+' da frente de serviço</small></span>'+ck+'</button>').join('')+
    (list.length===1?'<p class="phint" style="text-align:left;margin:2px 0 0">Única atividade desta área, selecionada automaticamente. Confirme antes de verificar.</p>':'');
}
function pUpdate(){
  const miss=[];if(!P.w)miss.push('trabalhador');if(!P.area)miss.push('área');if(!P.act)miss.push('atividade');
  $('#p-verify').disabled=miss.length>0;
  $('#p-hint').textContent=miss.length?'Falta escolher: '+miss.join(', ').replace(/, ([^,]*)$/,' e $1')+'.':'Tudo pronto. Toque em Verificar requisitos.';
}
function pRenderSide(){
  const h=loadHist(), t=h.filter(x=>isToday(x.ts));
  $('#p-stats').innerHTML='<div><b>'+t.length+'</b><span>Verificações hoje</span></div><div class="s-ok"><b>'+t.filter(x=>x.apto).length+'</b><span>Aptos</span></div><div class="s-bad"><b>'+t.filter(x=>!x.apto).length+'</b><span>Não aptos</span></div>';
  const rec=h.slice().sort((a,b)=>b.ts-a.ts).slice(0,6);
  $('#p-recent').innerHTML=rec.length?rec.map(x=>
    '<li><button type="button" data-ts="'+x.ts+'"><div><b>'+esc(x.w)+'</b><small>'+esc(x.front)+' — '+timeOf(x.ts)+'</small></div>'+resBadge(x.apto)+'</button></li>').join('')
    :'<li class="empty">Nenhuma verificação registrada ainda.</li>';
}
function pReset(){P.w=null;P.area=null;P.act=null;P.q='';$('#p-search').value='';pRenderWorkers();pRenderAreas();pRenderActs();pUpdate();pRenderSide();}
function pNew(){pRun++;pReset();pView('home');window.scrollTo(0,0);$('#p-search').focus();}

$('#p-search').addEventListener('input',e=>{P.q=e.target.value;pRenderWorkers();});
$('#p-workers').addEventListener('click',e=>{
  const b=e.target.closest('.pw');if(!b)return;
  P.w=b.dataset.id;pRenderWorkers();pUpdate();
  const f=$('#p-workers [data-id="'+P.w+'"]');if(f)f.focus();
});
$('#p-sel').addEventListener('click',e=>{if(e.target.closest('#p-unsel')){P.w=null;pRenderWorkers();pUpdate();$('#p-search').focus();}});
$('#p-areas').addEventListener('click',e=>{
  const b=e.target.closest('.pc');if(!b)return;
  P.area=AREAS[+b.dataset.i];
  const list=ACTIVITIES.filter(a=>a.front===P.area);
  P.act=list.length===1?list[0].id:(list.some(a=>a.id===P.act)?P.act:null);
  pRenderAreas();pRenderActs();pUpdate();
  const f=$('#p-areas [data-i="'+b.dataset.i+'"]');if(f)f.focus();
});
$('#p-acts').addEventListener('click',e=>{
  const b=e.target.closest('.pc');if(!b)return;
  P.act=b.dataset.id;pRenderActs();pUpdate();
  const f=$('#p-acts [data-id="'+P.act+'"]');if(f)f.focus();
});
$('#p-verify').addEventListener('click',pVerify);

function pVerify(){
  const w=WORKERS.find(x=>x.id===P.w), a=ACTIVITIES.find(x=>x.id===P.act);
  if(!w||!a||!P.area)return;
  const r=evaluate(w,a);          // mesma regra do módulo SST
  const my=++pRun;
  const box=$('#p-result');
  pView('result');
  box.innerHTML='<div class="pverdict scanning" role="status"><div class="pbar"><i></i></div><div class="pv-sub">Verificando requisitos…</div><p style="margin:0">'+esc(w.name)+' — '+esc(a.name)+' ('+esc(a.front)+')</p></div>';
  box.tabIndex=-1;box.focus();window.scrollTo(0,0);
  setTimeout(()=>{
    if(my!==pRun)return;
    const rec=recordCheck(w,a,r,'portaria');
    box.innerHTML=pResultHTML(w,a,r,rec.ts);
    pRenderSide();
  },reduceMotion()?0:900);
}

function pResultHTML(w,a,r,ts){
  const apto=r.apto;
  let h='<div class="pverdict stamp '+(apto?'apto':'nao')+'" role="status"><div class="pv-icon">'+(apto?IC.bigOk:IC.bigBad)+'</div><div><div class="pv-word">'+(apto?'APTO':'NÃO APTO')+'</div><div class="pv-sub">'+(apto?'Acesso autorizado':'Acesso não autorizado')+'</div></div></div>';
  r.alerts.forEach(al=>{
    h+='<div class="palert" role="alert">'+bigIc(IC.warn)+'<div><span class="tag t-warn">ATENÇÃO</span> <b style="margin-left:6px">'+al.name+' próximo do vencimento</b><div>Vence '+(al.days===0?'hoje':'em '+plural(al.days,'dia','dias'))+' ('+al.date+'). '+(apto?'O acesso está autorizado. Avise o trabalhador e o gestor para renovar.':'Este documento não é o motivo do bloqueio.')+'</div></div></div>';
  });
  h+='<dl class="pfacts">'+[['Trabalhador',w.name,'Matrícula '+w.reg],['Empresa',w.company,''],['Área de destino',a.front,''],['Atividade',a.name,''],['Consulta',dateOf(ts)+' às '+timeOf(ts),'']]
    .map(f=>'<div><dt>'+f[0]+'</dt><dd>'+esc(f[1])+(f[2]?'<small>'+esc(f[2])+'</small>':'')+'</dd></div>').join('')+'</dl>';
  if(!apto){
    h+='<section class="psec bad"><h2>Motivo do bloqueio</h2><ul class="pbl">'+r.blockers.map(b=>{
      const q=findReq(reqKey(b,w,a));
      return '<li><div class="l">'+tagFor(b)+'</div>'+
        '<div class="m"><b>'+b.name+'</b><small>'+(b.group==='w'?'Requisito do trabalhador':'Requisito da frente de serviço')+' — '+b.desc+'</small><small>'+(b.s==='absent'?'Nenhum registro encontrado.':b.validity+'.')+'</small></div>'+
        '<div class="m">'+(q?reqTag(q)+'<small>Enviada às '+timeOf(q.ts)+' e encaminhada para '+esc(q.to)+'. A solicitação não libera o acesso.</small>':'<small>Nenhuma solicitação de regularização registrada.</small>')+'</div></li>';
    }).join('')+'</ul><p class="pnote">O acesso só é liberado depois da regularização. A portaria não aprova documentos nem libera o trabalhador.</p></section>';
  }
  const okItems=r.items.filter(i=>i.s==='ok'||i.s==='expiring');
  h+='<section class="psec"><h2>Requisitos atendidos ('+r.met+' de '+r.total+')</h2>'+
    (okItems.length?'<div class="pchips">'+okItems.map(i=>i.s==='expiring'?'<span class="pchip warn">'+IC.warn+i.name+' — '+i.label.toLowerCase()+'</span>':'<span class="pchip">'+IC.ok+i.name+'</span>').join('')+'</div>':'<p class="pnote" style="margin-top:0">Nenhum requisito atendido.</p>')+'</section>';
  h+='<div class="pactions"><button class="pcta" id="p-new">Nova verificação</button><button class="pcta sec" id="p-hist">Ver histórico recente</button></div>';
  return h;
}
$('#p-result').addEventListener('click',e=>{
  if(e.target.closest('#p-new'))pNew();
  else if(e.target.closest('#p-hist')){pRun++;pRenderHist();pView('history');window.scrollTo(0,0);}
});

/* --- histórico e detalhe --- */
function pRenderHist(){
  const h=loadHist().slice().sort((a,b)=>b.ts-a.ts);
  $('#p-hist-tbl').innerHTML=h.length?'<table><thead><tr><th>Data e horário</th><th>Trabalhador</th><th>Empresa</th><th>Área</th><th>Atividade</th><th>Resultado</th><th><span class="sr">Detalhes</span></th></tr></thead><tbody>'+
    h.map(x=>{const w=wByName(x.w)||{};return '<tr class="row"><td>'+dateOf(x.ts)+'<div class="rd">'+timeOf(x.ts)+'</div></td><td><b>'+esc(x.w)+'</b><div class="rd">'+esc(x.reg||w.reg||'—')+'</div></td><td>'+esc(x.company||w.company||'—')+'</td><td>'+esc(x.front)+'</td><td>'+esc(x.act)+'</td><td>'+resBadge(x.apto)+'</td><td><button type="button" class="btn ghost mini" style="min-height:40px" data-ts="'+x.ts+'">Detalhes</button></td></tr>';}).join('')+'</tbody></table>'
    :'<div class="empty">Nenhuma verificação registrada.</div>';
}
let pdTrigger=null;
function pDetail(ts,trigger){
  const x=loadHist().find(e=>String(e.ts)===String(ts));if(!x)return;
  pdTrigger=trigger;
  const w=wByName(x.w)||{};
  const rows=[['Trabalhador',x.w],['Matrícula',x.reg||w.reg||'—'],['Empresa',x.company||w.company||'—'],['Área',x.front],['Atividade',x.act],['Consulta',dateOf(x.ts)+' às '+timeOf(x.ts)]];
  let h='<div class="pd-res">'+(x.apto?'<span class="tag t-ok">'+IC.ok+'APTO — Acesso autorizado</span>':'<span class="tag t-abs">'+IC.bad+'NÃO APTO — Acesso não autorizado</span>')+'</div>'+
    '<dl class="m-dl">'+rows.map(f=>'<div><dt>'+f[0]+'</dt><dd>'+esc(f[1])+'</dd></div>').join('')+'</dl>';
  if(x.pend&&x.pend.length){
    h+='<p class="pd-h">Motivo do bloqueio</p><ul class="pbl">'+x.pend.map(p=>{const i=p.lastIndexOf(' — ');return '<li><div class="l">'+tagBySt(p.slice(i+3))+'</div><div class="m"><b>'+esc(p.slice(0,i))+'</b></div></li>';}).join('')+'</ul>';
    const qs=loadReq().filter(q=>(q.scope===x.w||q.scope===x.front)&&x.pend.some(p=>p.indexOf(q.req+' — ')===0));
    h+=qs.length?'<p class="pd-h">Solicitações registradas</p><ul class="pbl">'+qs.map(q=>'<li><div class="l">'+reqTag(q)+'</div><div class="m"><b>'+esc(q.req)+'</b><small>Enviada às '+timeOf(q.ts)+'. Não libera o acesso.</small></div></li>').join('')+'</ul>':'<p class="pnote">Nenhuma solicitação de regularização registrada.</p>';
  }
  const al=(x.alertDet&&x.alertDet.length)?x.alertDet:(x.alerts||[]);
  if(al.length)h+='<p class="pd-h">Atenção</p><div class="pchips">'+al.map(t=>'<span class="pchip warn">'+IC.warn+esc(t)+'</span>').join('')+'</div>';
  $('#pd-body').innerHTML=h;
  $('#pd').hidden=false;$('#pd-close').focus();
}
function pdClose(){$('#pd').hidden=true;if(pdTrigger&&document.contains(pdTrigger))pdTrigger.focus();}
$('#pd-close').addEventListener('click',pdClose);
$('#pd').addEventListener('click',e=>{if(e.target===$('#pd'))pdClose();});
$('#pd').addEventListener('keydown',e=>{
  if(e.key==='Escape'){e.preventDefault();pdClose();}
  if(e.key==='Tab'){const f=[...$('#pd').querySelectorAll('button')];const a=f[0],z=f[f.length-1];
    if(e.shiftKey&&document.activeElement===a){e.preventDefault();z.focus();}
    else if(!e.shiftKey&&document.activeElement===z){e.preventDefault();a.focus();}}
});
$('#p-recent').addEventListener('click',e=>{const b=e.target.closest('[data-ts]');if(b)pDetail(b.dataset.ts,b);});
$('#p-hist-tbl').addEventListener('click',e=>{const b=e.target.closest('[data-ts]');if(b)pDetail(b.dataset.ts,b);});
$('#p-open-hist').addEventListener('click',()=>{pRenderHist();pView('history');window.scrollTo(0,0);});
$('#p-back').addEventListener('click',()=>{pView('home');pRenderSide();window.scrollTo(0,0);});

/* --- troca de modo --- */
$('#btn-to-portaria').addEventListener('click',()=>enter('portaria'));
$('#btn-to-sst').addEventListener('click',()=>enter('sst'));
$('#btn-logout-sst').addEventListener('click',logout);
$('#btn-logout-p').addEventListener('click',logout);
$('#btn-seed').addEventListener('click',()=>{saveHist(makeSeed());renderHist();});


/* Galeria dinâmica e carrossel manual, sem alterar as regras SST. */
const guides = [{"key": "documentos", "title": "Documentação", "desc": "Confira a validade e a presença dos documentos exigidos antes da atividade."}, {"key": "acesso", "title": "Controle de acesso", "desc": "Consulte o resultado da verificação antes de autorizar a entrada."}, {"key": "pendencias", "title": "Regularização", "desc": "Uma solicitação registrada não substitui a regularização do documento."}];
let guideIndex=0;
function renderGuide(){
 const item=guides[guideIndex];
 $('#guide-slide').innerHTML=`<img src="imagens/${item.key}.svg" alt=""><div><h3>${item.title}</h3><p>${item.desc}</p><small>${guideIndex+1} de ${guides.length}</small></div>`;
 $$('#guide-gallery button').forEach((b,i)=>{b.classList.toggle('is-active',i===guideIndex);b.setAttribute('aria-pressed',String(i===guideIndex));});
}
$('#guide-gallery').innerHTML=guides.map((g,i)=>`<button type="button" class="btn ghost" data-guide="${i}" aria-pressed="false"><img src="imagens/${g.key}.svg" alt="">${g.title}</button>`).join('');
$$('[data-guide]').forEach(b=>b.addEventListener('click',()=>{guideIndex=Number(b.dataset.guide);renderGuide();}));
$('#guide-prev').addEventListener('click',()=>{guideIndex=(guideIndex+guides.length-1)%guides.length;renderGuide();});
$('#guide-next').addEventListener('click',()=>{guideIndex=(guideIndex+1)%guides.length;renderGuide();});
renderGuide();

/* ===================== INÍCIO ===================== */
renderPickers();
resetResult();
updateNavCount();
const hs=(location.hash||'').toLowerCase();
if(hs==='#portaria')enter('portaria');else if(hs==='#sst')enter('sst');
})();
