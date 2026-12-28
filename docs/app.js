'use strict';
const $ = id => document.getElementById(id);
const storeKey='radar_cedears_watch_v1';
let dataset=null,view='acciones',tracked=new Set(),selected=null,paper=null;
try{tracked=new Set(JSON.parse(localStorage.getItem(storeKey)||'[]'));}catch(e){}
const esc=v=>String(v==null?'—':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const usd=v=>(v==null||!Number.isFinite(Number(v)))?'—':'US$ '+Number(v).toLocaleString('es-AR',{minimumFractionDigits:2,maximumFractionDigits:3});
const fmt=v=>(v==null||!Number.isFinite(Number(v)))?'—':Number(v).toLocaleString('es-AR',{maximumFractionDigits:2});
const tone=t=>(['up','caution','watch','down','wait','hold','neutral'].includes(t)?t:'neutral');
const visibleScore=x=>x?.score_decision??null;
const signalLabel=s=>s;
const ruleValue=path=>path.split('.').reduce((v,k)=>v?.[k],dataset?.meta?.rules);
function applyRules(){document.querySelectorAll('[data-rule]').forEach(el=>{const v=ruleValue(el.dataset.rule);if(v!=null)el.textContent=fmt(v);});}
const badge=(s,t)=>{const kind=s==='COMPRA CONDICIONAL'?'up':s==='COMPRA CON PRECAUCIÓN'?'caution':String(s||'').startsWith('VIGILAR COMPRA')?'watch':tone(t);const label=signalLabel(s||'SIN DATOS');const prefix=kind==='caution'?'△':kind==='up'?'▲':kind==='watch'?'◆':kind==='down'||/REDUCIR|SALIR/.test(label)?'▼':'●';return `<span class="pill ${kind}" aria-label="${esc(label)}"><span aria-hidden="true">${prefix}</span> ${esc(label)}</span>`;};
const upcomingEarnings=x=>{
 const e=x?.earnings;if(!e?.date||!/^\d{4}-\d{2}-\d{2}$/.test(e.date))return null;
 const today=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Argentina/Buenos_Aires',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 const timestamp=Date.parse(e.date+'T00:00:00Z');
 if(!Number.isFinite(timestamp)||new Date(timestamp).toISOString().slice(0,10)!==e.date)return null;
 const n=Math.round((timestamp-Date.parse(today+'T00:00:00Z'))/86400000);
 return n>=0?{...e,days_until:n}:null;
};
const eventHtml=x=>{
 if(x.earnings_is_etf)return '<span class="muted">ETF</span>';
 const e=upcomingEarnings(x);
 if(!e)return '<span class="muted" title="Fecha no verificada en Nasdaq y Yahoo Finance">Sin dato</span>';
 const soon=e.sessions!=null && e.sessions<ruleValue('earnings_sessions');
 const source=esc([e.source,e.time_label,e.stale?'Caché de '+e.cache_age_days+' días':'', 'Fecha indicativa'].filter(Boolean).join(' · '));
 return `<span class="${soon?'balance-alert urgent':e.stale?'balance-alert soon':'muted'}" title="${source}">${soon?'⚠ ':''}${day(e.date)}${e.sessions!=null?'<small>'+fmt(e.sessions)+' ruedas'+(e.stale?' · caché':'')+'</small>':''}</span>`;
};
const barScore=(x)=>{const v=visibleScore(x);return v==null?'<span class="muted">—</span>':`<span class="score ${v>=(ruleValue('entry')??Infinity)?'good':v<ruleValue('exit')?'bad':''}">${fmt(v)}</span>`;};
const day=(s)=>{if(!s)return '—';try{return new Date(s+'T12:00:00').toLocaleDateString('es-AR')}catch(e){return s}};
const group=s=>{s=String(s||'');if(s==='COMPRA CONDICIONAL'||s==='COMPRA CON PRECAUCIÓN')return 'compra';if(s==='ESPERAR RETROCESO')return 'vigilancia';if(s.includes('REDUCIR')||s.includes('SALIR'))return 'venta';if(s.includes('MANTENER'))return 'esperar';if(s.includes('SIN DATOS')||s.includes('SUBYACENTE')||s.includes('VIEJOS'))return 'sindatos';return 'esperar'};
function setTab(t){view=t;document.querySelectorAll('.tab').forEach(x=>{x.classList.toggle('active',x.dataset.tab===t);x.setAttribute('aria-current',x.dataset.tab===t?'page':'false')});[['acciones','pageAcciones'],['rebotes','pageRebotes'],['sectores','pageSectores'],['cartera','pageCartera'],['simulador','pageSimulador'],['metodo','pageMetodo']].forEach(([k,id])=>$(id).classList.toggle('hidden',k!==t));if(t==='cartera')renderTracked();}
function baseline(){return {meta:{source:'Catálogo local · pendiente de ejecución inicial',universe_size:0,mapped_us:0,download_coverage:0},macro:{state:'NO VERIFICADO'},assets:[],sectors:[]}}

const precise=v=>v==null?'—':Number(v).toLocaleString('es-AR',{maximumFractionDigits:6});
const timeFor=x=>x?.last_at||x?.data?.last_at;
const stale=x=>!x?.data||x.fresh===false||!Number.isFinite(Date.parse(timeFor(x)))||
 (Date.now()-Date.parse(timeFor(x)))>3600000*(ruleValue('stale_hours')??36);
const action=x=>stale(x)?badge(x?.data?'DESACTUALIZADO':'SIN DATOS','neutral'):badge(x.signal,x.tone);
const sizing=x=>x.size_factor==null?'—':fmt(x.size_factor*100)+'%';
const latestLabel=x=>timeFor(x)?argTime(timeFor(x)):'Sin dato';
const localLabel=x=>x.local?('ARS '+fmt(x.local.ars/1e6)+' M'+(x.local.stale?' · anterior':'')):'Sin dato';
const atrLabel=v=>v==null?'—':(v>0?'+':'')+fmt(v)+' ATR';
function renderHeader(){
 const m=dataset.meta||{}, a=dataset.assets||[], macro=dataset.macro||{};
 const valid=a.filter(x=>!stale(x)), healthy=valid.length>0;
 const banner=$('criticalBanner');
 const last=m.completed_at_utc||m.generated_at_utc;
 $('liveIndicator').innerHTML='<i></i> '+(healthy?'Corte disponible':'Revisar datos');
 $('heroLast').textContent=last?'Última publicación · '+argTime(last)+' ARG':'Sin publicación';
 $('assetCount').textContent=fmt(a.length);
 $('mappedCount').textContent=fmt(a.filter(x=>x.liquid).length)+' con volumen local suficiente';
 $('buyCount').textContent=fmt(valid.filter(x=>x.entry&&x.liquid&&!m.rules?.hedges?.includes(x.usa)).length);
 $('buyCaption').textContent='Entradas con liquidez local · sin coberturas';
 $('coverageCount').textContent=fmt(m.download_coverage)+'%';
 $('macroValue').textContent=macro.state||'Sin dato';
 $('macroSub').textContent='VIX '+fmt(macro.vix)+' · Riesgo '+fmt(macro.factor!=null?100*macro.factor:null)+'%';
 $('footerSource').textContent=(m.rules_version||'')+' · '+(m.source||'Sin datos');
 $('liquidLabel').textContent='Promedio de '+fmt(m.rules?.liquidity_sessions)+' ruedas desde ARS '+fmt(m.rules?.min_cedear_ars);
 banner.className='critical '+(healthy?'ok':'bad');
 banner.textContent=healthy?'Cierre de señales del '+day(m.paper_snapshot_day)+' · '+fmt(valid.length)+' lecturas vigentes. '+(a.length-valid.length)+' instrumentos sin lectura reciente o sin mapeo USA.':'Datos desactualizados o incompletos. '+(refreshError||'Revisá la fecha de cierre y GitHub Actions.');
 $('sourceStatus').innerHTML=Object.entries({...sourceStates,...m.sources}).map(([k,v])=>`<span><b>${esc(k)}</b> ${esc(v)}</span>`).join('');
}
function fillFilters(){const ss=[...new Set((dataset.assets||[]).map(x=>x.sector).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'es'));
 const sector=$('sectorFilter').value;
 $('sectorFilter').innerHTML='<option value="">Todos los sectores</option>'+ss.map(s=>`<option value="${esc(s)}">${esc(s)}</option>`).join('');$('sectorFilter').value=ss.includes(sector)?sector:'';}
function renderAssets(){const q=$('searchInput').value.toLowerCase().trim(),sector=$('sectorFilter').value,sig=$('signalFilter').value,sort=$('sortFilter').value;
 let arr=(dataset.assets||[]).filter(x=>(!q||(x.ticker||'').toLowerCase().includes(q)||(x.usa||'').toLowerCase().includes(q)||(x.sector||'').toLowerCase().includes(q))&&(!sector||x.sector===sector)&&(!sig||(stale(x)?'sindatos':group(x.signal))===sig)&&(!$('liquidOnly').checked||x.liquid));
 const importance=x=>({compra:0,vigilancia:1,esperar:2,venta:3,sindatos:4}[group(x.signal)]??5);
 arr.sort((a,b)=>sort==='ticker'?a.ticker.localeCompare(b.ticker):sort==='worst'?(visibleScore(a)??Infinity)-(visibleScore(b)??Infinity):sort==='priority'||sort==='signal'?importance(a)-importance(b)||(visibleScore(b)??-Infinity)-(visibleScore(a)??-Infinity):(visibleScore(b)??-Infinity)-(visibleScore(a)??-Infinity));
 $('rowCount').textContent=arr.length+' / '+(dataset.assets||[]).length+' instrumentos';

 const visible=arr;
 $('assetRows').innerHTML=visible.map(x=>{
   const d=x.data||{};
   return `<tr tabindex="0" data-ticker="${esc(x.ticker)}">
   <td>${esc(x.ticker)}<span class="ticker-sub">${esc(x.usa||'Sin mapeo')} · ${esc(x.sector)}</span></td>
   <td>${barScore(x)}</td>
   <td>${action(x)}<small>${x.entry&&!stale(x)?esc(x.kind)+' · '+sizing(x):d.extended&&!stale(x)?'Al volver · '+sizing(x):''}</small></td>
   <td>${usd(d.price)}${x.quote?'<small class="tentative">'+usd(x.quote.price)+' provisorio</small>':''}</td>
   <td>${atrLabel(d.dist21_atr)}<small>${usd(d.ma21)}${d.sma21_age==null?'':' · '+fmt(d.sma21_age)+' r'}</small></td>
   <td>${fmt(d.rsi14d)}<small>${fmt(d.macd_hist_d)}</small></td><td>${eventHtml(x)}</td>
   <td>${esc(d.trend)}<small>${d.floor200?'Rebote en SMA200':''}</small></td>
   <td>${fmt(d.rvol20)}×</td><td class="${x.liquid?'':'muted'}">${localLabel(x)}</td>
   <td>${esc(latestLabel(x))}${x.quote?'<small>Provisorio '+esc(argTime(x.quote.at))+'</small>':''}<small class="tentative">${esc((x.quality||[]).join(' · '))}</small></td></tr>`;
 }).join('')||'<tr><td colspan="11">Sin coincidencias.</td></tr>';
 $('assetRows').querySelectorAll('tr[data-ticker]').forEach(el=>{const act=()=>openDetails('asset',el.dataset.ticker);el.onclick=act;el.onkeydown=(e)=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();act()}}});}

function renderRebounds(){
 const rows=dataset.assets.filter(a=>dataset.rebounds?.includes(a.ticker)&&!stale(a));
 $('reboundRows').innerHTML=[false,true].map(weak=>{
   const group=rows.filter(a=>a.data.weak===weak);
   return `<h3 class="paper-subtitle">${weak?'Bajo SMA200 · riesgo mayor':'Sobre SMA200 · retroceso en tendencia'} · ${group.length}</h3>`+
    (group.length?`<div class="tablebox"><table><thead><tr><th>CEDEAR</th><th>Puntaje</th><th>RSI previo → hoy</th><th>SMA21 previa → hoy</th><th>Gatillo</th><th>Tamaño</th><th>Stop · objetivo</th><th>Balance</th><th>Señal</th></tr></thead><tbody>${group.map(x=>{
      const d=x.data;
      return `<tr data-rebound="${esc(x.ticker)}"><td><button class="linkbutton">${esc(x.ticker)}</button></td><td>${barScore(x)}</td><td>${fmt(d.prior_rsi)} → ${fmt(d.rsi14d)}</td>
      <td>${atrLabel(d.prior_dist)} → ${atrLabel(d.dist21_atr)}</td><td>${esc(d.trigger)}</td><td>${x.entry?sizing(x):'—'}</td>
      <td>${usd(d.invalid_usd)} · ${usd(d.target_usd)}</td><td>${eventHtml(x)}</td><td>${action(x)}${x.liquid?'':' · Sin volumen suficiente o verificable'}</td></tr>`;
    }).join('')}</tbody></table></div>`:'<p class="muted">Sin giros confirmados en esta categoría.</p>');
 }).join('');
 for(const el of $('reboundRows').querySelectorAll('[data-rebound]'))el.onclick=()=>openDetails('asset',el.dataset.rebound);
}

function renderTop5(){
 const root=$('top5Cards');
 const arr=(dataset.top5||[]).map(t=>dataset.assets.find(a=>a.ticker===t)).filter(x=>x&&!stale(x));
 $('top5Generated').textContent='Cierre '+day(dataset.meta?.paper_snapshot_day);
 if(!arr.length){root.innerHTML='<p class="muted">Sin entradas recientes con liquidez verificada.</p>';return;}
 root.innerHTML=arr.map((x,i)=>`<article class="top5-card" data-top5="${esc(x.ticker)}" tabindex="0" role="button" aria-label="Ver ficha de ${esc(x.ticker)}">
  <div class="top5-heading"><span class="top5-number">${i+1}</span><div><h3>${esc(x.ticker)} <small>${esc(x.usa)}</small></h3><small>${esc(x.sector)}</small></div><strong class="top5-score">${fmt(visibleScore(x))}<span>/100</span></strong></div>
  <div class="top5-pills">${action(x)}${eventHtml(x)}</div>
  <div class="top5-stats"><div><span>Cierre USD</span><strong>${usd(x.data.price)}</strong></div><div><span>Dist. SMA21</span><strong>${atrLabel(x.data.dist21_atr)}</strong></div><div><span>RVOL20</span><strong>${fmt(x.data.rvol20)}×</strong></div><div><span>RS vs SPY · 20 r</span><strong>${signedPct(x.data.rs_spy20)}</strong></div></div>
  <div class="top5-footer"><span>${esc(x.kind)} · ${sizing(x)} del riesgo</span><span>Ver ficha ›</span></div>
 </article>`).join('');
 root.querySelectorAll('[data-top5]').forEach(el=>{
   const act=()=>openDetails('asset',el.dataset.top5);
   el.onclick=act;el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();act()}};
 });
}

function renderSectors(){const arr=[...(dataset.sectors||[])].sort((a,b)=>(visibleScore(b)??-1)-(visibleScore(a)??-1));$('sectorCards').innerHTML=arr.length?arr.map(x=>`<article class="sector-card" data-sector="${esc(x.sector)}" tabindex="0"><div class="sector-heading"><div><h3>${esc(x.sector)}</h3><small>ETF proxy: ${esc(x.proxy)} · USD</small></div><div class="sector-score">${fmt(visibleScore(x))}<span>/100</span></div></div><div class="meter"><span style="width:${Math.min(100,Math.max(0,visibleScore(x)??0))}%"></span></div><p class="sector-info">${esc(x.data?.trend||'Sin lectura')} · RSI14 ${fmt(x.data?.rsi14d)} · ROC20 ${fmt(x.data?.roc20)}%</p><div class="sector-action">${action(x)}<span class="muted">Detalle ›</span></div></article>`).join(''):'<p class="muted">Pendiente del primer corte automático.</p>';
 $('sectorCards').querySelectorAll('[data-sector]').forEach(el=>{const act=()=>openDetails('sector',el.dataset.sector);el.onclick=act;el.onkeydown=(e)=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();act()}}});}
function renderTracked(){const arr=(dataset.assets||[]).filter(x=>tracked.has(x.ticker));$('trackedCount').textContent=tracked.size;$('watchRows').innerHTML=arr.length?arr.map(x=>`<div class="watch-card" data-watch="${esc(x.ticker)}" tabindex="0"><div><h3>${esc(x.ticker)} · ${esc(x.usa||'sin USD')}</h3><small>${esc(x.sector)}</small></div><div>${action(x)}</div><div class="muted">Score ${fmt(visibleScore(x))}/100 · cierre ${esc(latestLabel(x))} ARG</div></div>`).join(''):'<p class="muted">Todavía no marcaste instrumentos. Elegí un ticker en «Acciones y ETFs» y tocá «Seguir».</p>';$('watchRows').querySelectorAll('[data-watch]').forEach(el=>{el.onclick=()=>openDetails('asset',el.dataset.watch);el.onkeydown=e=>{if(e.key==='Enter'){openDetails('asset',el.dataset.watch)}}})}

function detailContent(x,type){
 const d=x.data||{}, isAsset=type==='asset';
 const metric=(key,value)=>`<div class="detail-metric"><label>${esc(key)}</label><strong>${esc(value)}</strong></div>`;
 const families=Object.entries(ruleValue('family_caps')||{}).map(([name,cap])=>`<div><span>${esc(name)}</span><meter min="0" max="${fmt(cap)}" value="${Number(d[name])||0}"></meter><b>${fmt(d[name])} / ${fmt(cap)}</b></div>`).join('');
 return `<div class="detail-top"><span class="eyebrow">${isAsset?'CEDEAR · USD':'SECTOR · ETF'} · ${esc(x.usa||x.proxy)}</span><h2>${esc(isAsset?x.ticker:x.sector)} · ${usd(d.price)}</h2>
 <p>Último dato confirmado · ${esc(latestLabel(x))} ARG · ${esc(x.sector)}</p>
 ${x.quote?'<p class="tentative">Provisorio · '+usd(x.quote.price)+' · '+esc(argTime(x.quote.at))+' ARG</p>':''}
 <div class="detail-badges">${action(x)} ${badge(d.trend||'SIN TENDENCIA','neutral')} <span class="score-label">Score ${fmt(visibleScore(x))}/100</span></div></div>
 ${scoreSpectrum(x)}
 <div class="families">${families}</div>
 <section class="score-history-panel"><h3>Evolución del puntaje</h3><div id="scoreHistory" aria-live="polite">Cargando historial del puntaje…</div></section>
 <section id="priceChart" class="price-chart" aria-live="polite">Cargando gráfico…</section>
 <div class="detail-section"><h3>Lectura de la señal</h3><ul>${[...(x.quality||[]),...(x.reasons||[])].map(t=>'<li>'+esc(t)+'</li>').join('')}</ul></div>
 <div class="detail-metrics">
 ${[21,50,200].map(n=>metric('SMA'+n+' · '+usd(d['ma'+n]),atrLabel(d['dist'+n+'_atr']))).join('')}
 ${metric('Último cruce al alza · SMA21',d.since_up==null?'Sin cruce':fmt(d.since_up)+' ruedas')}
 ${metric('Última pérdida · SMA21',d.since_down==null?'Sin cruce':fmt(d.since_down)+' ruedas')}
 ${metric('Último apoyo · SMA200',d.since_floor==null?'Sin apoyo':fmt(d.since_floor)+' ruedas')}
 ${metric('Avance 5 ruedas',atrLabel(d.advance_atr))}${metric('Variación 20 ruedas',signedPct(d.roc20))}
 ${metric('RSI · D / S / M',[d.rsi14d,d.rsi21w,d.rsi21m].map(fmt).join(' / '))}
 ${metric('MACD hist. · D / S / M',[d.macd_hist_d,d.macd_hist_w,d.macd_hist_m].map(fmt).join(' / '))}
 ${metric('Estocástico · ADX14',fmt(d.stoch)+' · '+fmt(d.adx14))}
 ${metric('Pendiente SMA21 · 3 r',atrLabel(d.slope21_atr))}
 ${metric('Cambio RSI · MACD en 3 r',fmt(d.delta_rsi)+' · '+fmt(d.delta_macd))}
 ${metric('RS vs QQQ · 20 r',signedPct(d.rs_qqq20))}
 ${metric('RVOL20 · RS vs SPY',fmt(d.rvol20)+'× · '+signedPct(d.rs_spy20))}
 </div>
 <div class="detail-section"><h3>Escenario al precio de cierre</h3>
 <p>${x.entry&&!stale(x)?esc(x.kind)+' · '+sizing(x)+' del riesgo base antes de aplicar la macro.':d.extended?'Tamaño al primer retroceso · '+sizing(x)+' del riesgo base.':'Niveles de referencia para estudiar.'} La simulación ajusta el stop y el objetivo al precio de ejecución.</p>
 <div class="detail-metrics">${metric('ATR14',usd(d.atr14))}${metric('Stop inicial',usd(d.invalid_usd))}${metric('Objetivo · '+fmt(x.tp_r)+' R',usd(d.target_usd))}${metric('Beta · 63 ruedas',fmt(d.beta))}</div>
 ${isAsset?`<p>Volumen local · ${localLabel(x)} al ${day(x.local?.date)} · ${x.liquid?'Dentro del universo simulado':'Volumen insuficiente o sin verificar'}</p>
 <p>Balance · ${eventHtml(x)} ${esc(x.earnings?.source||'')} ${esc(x.earnings?.time_label||'')}</p>`:''}
 <p class="muted">Fuente · Yahoo Finance. Las fechas son indicativas. Verificá vigencia y ratio en BYMA.</p></div>
 ${isAsset?`<div class="detail-buttons"><button id="trackingButton" class="btn">${tracked.has(x.ticker)?'✓ Dejar de seguir':'＋ Seguir / mi lista'}</button><button id="goSheet" class="btn btn-outline">Ver reglas</button></div>`:''}`;
}
let chartRequest=0;
const chartFile=s=>typeof s==='string'&&s&&!s.startsWith('^')?s.replace(/[^A-Za-z0-9.-]/g,'_')+'.json':null;
const chartMoney=v=>v==null?'—':'US$ '+Number(v).toLocaleString('es-AR',{minimumFractionDigits:2,maximumFractionDigits:2});
function chartSVG(series,levels={}){
 const keys=['c','m21','m50','m200'],colors={c:'#e5eeee',m21:'#5ee1c2',m50:'#f6c16b',m200:'#9f9aff'};
 if(!Array.isArray(series?.d)||series.d.length<2||series.d.length>90||!keys.every(k=>Array.isArray(series[k])&&series[k].length===series.d.length))throw new Error('Gráfico inválido');
 const valid=v=>typeof v==='number'&&Number.isFinite(v);
 if(!series.d.every(d=>/^\d{4}-\d{2}-\d{2}$/.test(d))||!keys.every(k=>series[k].every(v=>v===null||valid(v))))throw new Error('Datos inválidos');
 const values=keys.flatMap(k=>series[k]).filter(valid);
 if(!values.length)throw new Error('Sin precios');
 if(valid(levels.invalid_usd))values.push(levels.invalid_usd);
 const min=Math.min(...values),max=Math.max(...values),pad=Math.max((max-min)*.07,max*.005,0.01),lo=min-pad,hi=max+pad;
 const W=800,H=330,L=100,R=25,T=22,B=48,n=series.d.length;
 const x=i=>L+i*(W-L-R)/(n-1),y=v=>T+(hi-v)*(H-T-B)/(hi-lo),short=d=>d.slice(8,10)+'/'+d.slice(5,7);
 let svg=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Precio diario, SMA21, SMA50, SMA200 e invalidación"><title>Últimas ${n} ruedas completas · subyacente USD</title>`;
 for(let i=0;i<5;i++){const v=lo+(hi-lo)*i/4;svg+=`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="#28404a"/><text x="${L-8}" y="${y(v)+4}" text-anchor="end" fill="#a5b9c5" font-size="11">${esc(chartMoney(v))}</text>`;}
 for(const k of keys){let path='',connected=false;series[k].forEach((v,i)=>{if(valid(v)){path+=`${connected?'L':'M'}${x(i)},${y(v)} `;connected=true;}else connected=false;});svg+=`<path d="${path}" fill="none" stroke="${colors[k]}" stroke-width="${k==='c'?2.2:1.3}"/>`;}
 for(const [k,label,color] of [['invalid_usd','Invalidación','#f27b80'],['target_usd','Objetivo','#5ee1c2']]){
  const v=levels[k];if(valid(v)&&v>=lo&&v<=hi)svg+=`<line data-level="${k}" x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="${color}" stroke-dasharray="5 4"/><text x="${L+8}" y="${y(v)-5}" fill="${color}" font-size="11">${label} · ${esc(chartMoney(v))}</text>`;
 }
 for(const i of [...new Set([0,Math.round((n-1)/3),Math.round(2*(n-1)/3),n-1])])svg+=`<text x="${x(i)}" y="${H-14}" text-anchor="middle" fill="#a5b9c5" font-size="11">${short(series.d[i])}</text>`;
 for(let i=0;i<n;i++){
  const text=series.d[i]+' · Cierre '+chartMoney(series.c[i])+keys.slice(1).map(k=>' · SMA'+k.slice(1)+' '+chartMoney(series[k][i])).join('');
  const dx=(W-L-R)/(n-1),left=Math.max(L,x(i)-dx/2),right=Math.min(W-R,x(i)+dx/2);
  svg+=`<rect x="${left}" y="${T}" width="${right-left}" height="${H-T-B}" fill="transparent" tabindex="0" data-chart-tip="${esc(text)}" aria-label="${esc(text)}"><title>${esc(text)}</title></rect>`;
 }
 return svg+'</svg><div class="chart-legend"><span>Cierre</span><span style="color:#5ee1c2">SMA21</span><span style="color:#f6c16b">SMA50</span><span style="color:#9f9aff">SMA200</span><span style="color:#f27b80">┄ Invalidación</span><span style="color:#5ee1c2">┄ Objetivo dentro del rango</span></div><div class="chart-tooltip">Pasá el cursor o usá Tab para ver cada rueda.</div>';
}
async function loadChart(asset,type){
 const request=++chartRequest,host=$('priceChart'),name=chartFile(type==='sector'?asset.proxy:asset.usa);
 if(!host)return;
 const current=()=>request===chartRequest&&host===$('priceChart')&&$('detailModal').open;
 if(!name){host.textContent='Gráfico no disponible en este corte';return;}
 try{
  const data=await readJson('./charts/'+name);if(!current())return;
  host.innerHTML=chartSVG(data,asset.data||{});
  const tooltip=host.querySelector('.chart-tooltip');
  for(const el of host.querySelectorAll('[data-chart-tip]'))for(const event of ['mouseenter','focus'])el.addEventListener(event,()=>{tooltip.textContent=el.dataset.chartTip;});
 }catch(e){if(current())host.textContent='Gráfico no disponible en este corte';}
}

let scoreRequest=0;
function scoreHistorySVG(data){
 const points=data?.points;
 if(!Array.isArray(points)||points.length>90)throw new Error('Historial inválido');
 if(!points.length)return '<p>El historial comienza con el primer cierre disponible. Todavía no hay observaciones.</p>';
 const valid=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=100;
 if(!points.every(p=>/^\d{4}-\d{2}-\d{2}$/.test(p.date)&&typeof p.version==='string'&&typeof p.signal==='string'&&(p.score===null||valid(p.score))))throw new Error('Puntajes inválidos');
 const W=800,H=220,L=42,R=24,T=18,B=32,n=points.length;
 const x=i=>n===1?(W+L-R)/2:L+i*(W-L-R)/(n-1),y=v=>T+(100-v)*(H-T-B)/100;
 let svg=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Evolución del puntaje observado, escala de 0 a 100"><title>Puntajes observados; las versiones de reglas no se unen</title>`;
 for(const v of [0,25,50,75,100])svg+=`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="#28404a"/><text x="${L-8}" y="${y(v)+4}" text-anchor="end" fill="#a5b9c5" font-size="11">${v}</text>`;
 let path='',prev=null;
 for(let i=0;i<n;i++){
  const p=points[i];
  if(valid(p.score)){
   const connect=prev&&prev.version===p.version&&prev.date<p.date;
   path+=`${connect?'L':'M'}${x(i)},${y(p.score)} `;
   prev=p;
  }else prev=null;
 }
 svg+=`<path data-score-line d="${path}" fill="none" stroke="#5ee1c2" stroke-width="2.5"/>`;
 points.forEach((p,i)=>{
  const tip=day(p.date)+' · Score '+fmt(p.score)+'/100 · '+p.signal+' · Reglas '+p.version;
  if(valid(p.score))svg+=`<circle cx="${x(i)}" cy="${y(p.score)}" r="4" fill="#5ee1c2"/>`;
  const dx=n===1?W-L-R:(W-L-R)/(n-1),left=Math.max(L,x(i)-dx/2),right=Math.min(W-R,x(i)+dx/2);
  svg+=`<rect x="${left}" y="${T}" width="${right-left}" height="${H-T-B}" fill="transparent" tabindex="0" data-score-tip="${esc(tip)}" aria-label="${esc(tip)}"><title>${esc(tip)}</title></rect>`;
 });
 for(const i of [...new Set([0,Math.floor((n-1)/2),n-1])])svg+=`<text x="${x(i)}" y="${H-8}" text-anchor="middle" fill="#a5b9c5" font-size="11">${points[i].date.slice(8,10)}/${points[i].date.slice(5,7)}</text>`;
 const last=points[n-1],previous=points[n-2];
 const comparable=previous&&previous.version===last.version&&previous.date<last.date&&valid(previous.score)&&valid(last.score);
 const delta=comparable?last.score-previous.score:null;
 const change=delta===null?'Sin variación comparable todavía':(delta>0?'↑ +':delta<0?'↓ ':'→ ')+fmt(delta)+' puntos vs. cierre observado anterior';
 return svg+'</svg><p class="score-change">'+esc(change)+'</p><p class="score-tooltip" aria-live="polite">Último registro: '+esc(day(last.date))+' · '+esc(last.version)+'</p><p class="muted">Última observación registrada por cierre diario. '+n+' registros disponibles; no se reconstruye el pasado. Los cambios de reglas y datos faltantes cortan la línea. El puntaje no es una probabilidad ni una orden.</p>';
}
async function loadScoreHistory(asset){
 const request=++scoreRequest,host=$('scoreHistory');
 if(!host)return;
 const current=()=>request===scoreRequest&&host===$('scoreHistory')&&$('detailModal').open;
 const name=asset.score_history_file;
 if(!name){host.innerHTML='<p>El historial comenzará con el próximo corte publicado.</p>';return;}
 if(!/^(assets|sectors)-[A-Za-z0-9._-]+\.json$/.test(name)){host.textContent='Historial no disponible en este corte';return;}
 try{
  const data=await readJson('./scores/'+name);if(!current())return;
  host.innerHTML=scoreHistorySVG(data);
  const tip=host.querySelector('.score-tooltip');
  for(const el of host.querySelectorAll('[data-score-tip]'))for(const event of ['mouseenter','focus','click'])el.addEventListener(event,()=>{tip.textContent=el.dataset.scoreTip;});
 }catch(e){if(current())host.textContent='Historial no disponible en este corte';}
}
function scoreSpectrum(asset){
 const score=visibleScore(asset),valid=typeof score==='number'&&Number.isFinite(score)&&score>=0&&score<=100;
 return '<div class="score-spectrum"><div class="spectrum-labels"><span>Menor fortaleza</span><span>Mayor fortaleza</span></div><div class="spectrum-track" '+(valid?'role="meter" aria-label="Puntaje de decisión" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+score+'"':'')+'>'+(valid?'<span class="spectrum-marker" style="left:'+score+'%"></span>':'')+'</div><p>Lectura gradual del mismo puntaje. La señal combina fortaleza, condiciones de entrada y riesgo.</p></div>';
}

function openDetails(type,key){const x=type==='asset'?(dataset.assets||[]).find(v=>v.ticker===key):(dataset.sectors||[]).find(v=>v.sector===key);if(!x)return;selected={type,key};$('detailBody').innerHTML=detailContent(x,type);$('detailModal').showModal();loadChart(x,type);loadScoreHistory(x);const b=$('trackingButton');if(b)b.onclick=()=>{if(tracked.has(x.ticker))tracked.delete(x.ticker);else tracked.add(x.ticker);try{localStorage.setItem(storeKey,JSON.stringify([...tracked]))}catch(e){}renderHeader();renderTracked();b.textContent=tracked.has(x.ticker)?'✓ Dejar de seguir':'＋ Seguir / mi lista';};if($('goSheet'))$('goSheet').onclick=()=>{ $('detailModal').close();setTab('metodo')};}
// Humor editorial visible; no depende del motor, precios ni datos privados.
const martinQuotes=[
  'Martín compró ASTS para ir a la Luna. El -40% lo dejó en el subsuelo.',
  'Martín no promedia a la baja: está haciendo turismo por todos los pisos.',
  'Cuando Martín dice «es una corrección sana», el broker pide certificado médico.',
  'ASTS prometía conexión satelital. Martín terminó buscando señal en el sótano.',
  'Su stop loss no saltó. Aparentemente pidió vacaciones sin avisar.',
  'Martín no busca el piso: está financiando una excavación arqueológica.',
  'El RSI de ASTS estaba sobrevendido. El optimismo de Martín, sobrecomprado.',
  'Martín compró la ruptura. La que se rompió fue la calculadora del rendimiento.',
  'En su diccionario HODL significa «Hoy Otra Derrota Latente».',
  'Martín miró el MACD; el MACD vio el -40% y bajó la vista.',
  'La tesis era espacial. El gráfico eligió minería subterránea.',
  'Cuando Martín dijo «voy largo», nadie sabía que hablaba del tiempo de recuperación.'
];
let martinIndex=0;
function showMartinQuote(index){
  const label=$('martinQuote'),counter=$('martinCount');
  if(!label||!counter)return;
  martinIndex=((index%martinQuotes.length)+martinQuotes.length)%martinQuotes.length;
  label.textContent='«'+martinQuotes[martinIndex]+'»';
  counter.textContent=String(martinIndex+1).padStart(2,'0')+' / '+String(martinQuotes.length).padStart(2,'0');
  counter.setAttribute('aria-label','Frase '+(martinIndex+1)+' de '+martinQuotes.length);
}
if($('martinNext')){
  $('martinNext').addEventListener('click',()=>showMartinQuote(martinIndex+1));
  showMartinQuote(0);
  const reduceMotion=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if(!reduceMotion)window.setInterval(()=>{
    if(!document.hidden)showMartinQuote(martinIndex+1);
  },12000);
}


const signedUsd=v=>(v==null?'—':(Number(v)>=0?'+':'−')+usd(Math.abs(Number(v))));
const signedPct=v=>(v==null?'—':(Number(v)>0?'+':'')+fmt(v)+'%');
function linePaper(points, fills=[], initial=2000){
 const finite=v=>v!==null&&v!==undefined&&v!==''&&Number.isFinite(Number(v));
 const dateKey=v=>/^\d{4}-\d{2}-\d{2}/.test(String(v))?String(v).slice(0,10):'';
 const byDay=new Map();
 for(const p of points||[]){const date=dateKey(p?.date);if(date&&finite(p.equity))byDay.set(date,{...p,date,equity:Number(p.equity)});}
 const a=[...byDay.values()].sort((x,y)=>x.date.localeCompare(y.date));
 if(a.length<2)return '<p class="muted">La curva del patrimonio aparecerá con los próximos cierres registrados.</p>';
 initial=finite(initial)&&Number(initial)>0?Number(initial):2000;
 const money=(v,dec=2)=>'US$ '+Number(v).toLocaleString('es-AR',{minimumFractionDigits:0,maximumFractionDigits:dec});
 const signed=v=>(v<0?'−':v>0?'+':'')+money(Math.abs(v));
 const shortDate=s=>{const [y,m,d]=s.split('-');return d+'/'+m+(a[0].date.slice(0,4)!==a.at(-1).date.slice(0,4)?'/'+y.slice(2):'');};
 const eventName=v=>String(v||'').replace(/COMPRA\s+\d+\s*\/\s*\d+/gi,'COMPRA');
 const events=new Map();
 for(const f of fills||[]){const k=dateKey(f.date);if(!events.has(k))events.set(k,[]);events.get(k).push(f);}
 const values=[initial,...a.map(p=>p.equity),...a.filter(p=>finite(p.spy)).map(p=>Number(p.spy))],min=Math.min(...values),max=Math.max(...values);
 const margin=Math.max(initial*.01,(max-min)*.12,1);
 const nice=v=>{const n=10**Math.floor(Math.log10(v));return [1,2,2.5,5,10].find(k=>k*n>=v-1e-10)*n;};
 let step=nice((max-min+2*margin)/4),lo=Math.floor((min-margin)/step)*step;
 while(lo+4*step<max+margin){step=nice(step*1.01);lo=Math.floor((min-margin)/step)*step;}
 const hi=lo+4*step,dec=step<1?Math.min(6,Math.ceil(-Math.log10(step))+1):0;
 const W=900,H=330,L=115,R=740,T=45,B=250;
 const xx=i=>L+i*(R-L)/(a.length-1),yy=v=>B-(v-lo)/(hi-lo)*(B-T);
 const num=v=>Number(v).toFixed(2);
 const titleAt=p=>{
   const ops=(events.get(p.date)||[]).map(f=>eventName(f.action)+' · '+(finite(f.shares)?Number(f.shares).toLocaleString('es-AR',{maximumFractionDigits:6}):'—')+' acc. · '+(finite(f.amount_usd)?money(f.amount_usd):'monto no informado'));
   return shortDate(p.date)+' · Patrimonio '+money(p.equity)+' · SPY '+(finite(p.spy)?money(p.spy):'—')+' · Efectivo '+(finite(p.cash)?money(p.cash):'no informado')+' · Diferencia '+signed(p.equity-initial)+' · '+(ops.length?ops.join('; '):'Sin operaciones');
 };
 let svg=`<svg class="paper-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Patrimonio simulado por rueda, con referencia al capital inicial"><title>${esc('Patrimonio simulado · '+shortDate(a[0].date)+' a '+shortDate(a.at(-1).date))}</title>`;
 svg+='<text x="16" y="22" fill="#b7cbdc" font-size="13">Patrimonio (US$)</text>';
 for(let i=0;i<5;i++){const v=lo+i*step,y=num(yy(v));svg+=`<line x1="${L}" y1="${y}" x2="${R}" y2="${y}" stroke="#2a3b50"/><text x="${L-12}" y="${num(yy(v)+4)}" text-anchor="end" fill="#9eb4c9" font-size="12">${esc(money(v,dec))}</text>`;}
 const ticks=new Set(Array.from({length:Math.min(7,a.length)},(_,i)=>Math.round(i*(a.length-1)/(Math.min(7,a.length)-1))));
 for(const i of ticks){svg+=`<line x1="${num(xx(i))}" y1="${B}" x2="${num(xx(i))}" y2="${B+6}" stroke="#76899d"/><text x="${num(xx(i))}" y="${B+25}" text-anchor="middle" fill="#9eb4c9" font-size="12">${esc(shortDate(a[i].date))}</text>`;}
 svg+=`<text x="${(L+R)/2}" y="310" text-anchor="middle" fill="#b7cbdc" font-size="13">Rueda (fecha)</text><line x1="${L}" y1="${num(yy(initial))}" x2="${R}" y2="${num(yy(initial))}" stroke="#b9c8d6" stroke-dasharray="6 5"/><text x="${L+8}" y="${num(yy(initial)-12)}" fill="#d4e0eb" font-size="12">${esc('Capital inicial '+money(initial))}</text>`;
 const segment=(x1,y1,x2,y2,color)=>`<path d="M${num(x1)} ${num(yy(y1))} L${num(x2)} ${num(yy(y2))}" stroke="${color}" stroke-width="2.8" fill="none"/>`;
 for(let i=1;i<a.length;i++){
   if(finite(a[i-1].spy)&&finite(a[i].spy))svg+=segment(xx(i-1),a[i-1].spy,xx(i),a[i].spy,'#8eaaff');
   const v=a[i-1].equity,w=a[i].equity,x=xx(i-1),z=xx(i);
   if((v-initial)*(w-initial)<0){const cross=x+(initial-v)*(z-x)/(w-v);svg+=segment(x,v,cross,initial,v>=initial?'#48d7bd':'#f27b80')+segment(cross,initial,z,w,w>=initial?'#48d7bd':'#f27b80');}
   else svg+=segment(x,v,z,w,(v+w)/2>=initial?'#48d7bd':'#f27b80');
 }
 for(let i=0;i<a.length;i++){
   const p=a[i],x=xx(i),y=yy(p.equity),title=esc(titleAt(p));
   svg+=`<circle cx="${num(x)}" cy="${num(y)}" r="4" fill="${p.equity>=initial?'#48d7bd':'#f27b80'}" tabindex="0"><title>${title}</title></circle>`;
   const types=[...new Set((events.get(p.date)||[]).map(f=>String(f.reason||f.action).includes('STOP')?'stop':String(f.action).startsWith('COMPRA')?'buy':'sell'))];
   types.forEach((type,j)=>{const dx=x+(j-(types.length-1)/2)*15,dy=y+18;
     const shape=type==='stop'?`<rect x="${num(dx-4)}" y="${num(dy-4)}" width="8" height="8" fill="#f6c16b">`:type==='buy'?`<path d="M${num(dx)} ${num(dy-5)} l5 9 h-10 Z" fill="#48d7bd">`:`<path d="M${num(dx)} ${num(dy+5)} l5 -9 h-10 Z" fill="#f27b80">`;
     svg+=shape+`<title>${title}</title>`+(type==='stop'?'</rect>':'</path>');});
 }
 const last=a.at(-1);
 svg+=`<text x="${R+12}" y="${num(yy(last.equity)+4)}" fill="${last.equity>=initial?'#48d7bd':'#f27b80'}" font-size="14" font-weight="700">${esc(money(last.equity))}</text></svg>`;
 return '<div class="paper-chart-scroll">'+svg+'</div><div class="paper-legend"><span style="color:#8eaaff">━ SPY</span><span>┄ Capital inicial</span><span class="sma21-up">▲ Compra · patrimonio sobre el inicial</span><span class="sma21-down">▼ Venta · patrimonio bajo el inicial</span><span>■ Stop loss</span></div><p class="paper-graph-caption">'+esc('De '+shortDate(a[0].date)+' a '+shortDate(last.date)+' · Patrimonio final '+money(last.equity)+' · Variación '+signed(last.equity-initial))+'</p>';
}

function renderPaper(){
 const p=paper,stats=(dataset.statistics||[]).filter(s=>s.count>=Math.max(30,ruleValue('min_cases')||30));
 const cash=v=>v==null?'—':'US$ '+Number(v).toLocaleString('es-AR',{maximumFractionDigits:2});
 const signed=v=>v==null?'—':(v>=0?'+':'−')+cash(Math.abs(v));
 const color=v=>v<0?'sma21-down':v>0?'sma21-up':'muted';
 const no=(n,label)=>`<tr><td colspan="${n}">${esc(label)}</td></tr>`;
 const smallDay=s=>s?s.slice(8,10)+'/'+s.slice(5,7):'—';
 const tag=x=>esc((x.hedge?'Cobertura · ':'')+(x.kind||'anterior'));
 $('signalStats').innerHTML=stats.map(x=>`<tr><td>${esc(x.kind)}</td><td>${fmt(x.horizon)}</td><td>${fmt(x.count)}</td>
  <td>${signedPct(x.net)}</td><td>${signedPct(x.spy)}</td><td class="${color(x.excess)}">${fmt(x.excess)} pp</td>
  <td class="${color(x.r)}">${fmt(x.r)} R</td></tr>`).join('')||no(7,'Aún no hay 30 casos comparables por tipo y horizonte.');
 if(!p){$('paperStatus').textContent='Sin corte verificable de la cartera. Las señales se actualizan por separado.';return;}
 const start=p.initial_capital,invested=p.equity-p.cash,positions=p.positions||[],closed=p.closed_trades||[];
 const benchmark=p.spy_equity,unpriced=p.unpriced_symbols||[];
 const mismatch=p.snapshot_id!==dataset.meta?.snapshot_id;
 const cutoff=p.observed_at?argTime(p.observed_at)+' ARG':day(p.valuation_session);
 $('paperCut').textContent='Última rueda registrada · '+day(p.valuation_session)+' · Consulta '+cutoff;
 $('paperStatus').textContent=[mismatch?'Atención, este corte difiere del radar.':'',p.provisional?'Valuación intradía provisoria.':'Valuación al cierre.',
   p.execution_mode==='open'?'Ejecución a la apertura siguiente.':'Ejecución al precio observado en la rueda siguiente.',
   unpriced.length?'Último precio conservado para '+unpriced.join(', ')+'.':'','Sólo simulación.'].filter(Boolean).join(' ');
 $('paperEquity').textContent=cash(p.equity);
 $('paperEquitySub').textContent='Capital inicial '+cash(start);
 $('paperCash').textContent=cash(p.cash);
 $('paperCashSub').textContent=fmt(100*p.cash/p.equity)+'% del patrimonio';
 $('paperInvested').textContent=cash(invested);
 $('paperInvestedSub').textContent=positions.length+' posiciones · '+fmt(100*invested/p.equity)+'%';
 $('paperReturn').textContent=signed(p.equity-start);
 $('paperReturnSub').textContent=signedPct(p.return_pct)+' neto';
 $('paperTrades').textContent=fmt(closed.filter(x=>!x.partial).length);
 $('paperTradesSub').textContent='Cierres · '+(p.fills||[]).length+' ejecuciones';
 let peak=start,dd=0;
 for(const x of p.equity_history){peak=Math.max(peak,x.equity);dd=Math.min(dd,100*(x.equity/peak-1));}
 $('paperDD').textContent=signedPct(dd);
 $('paperGraph').innerHTML=linePaper(p.equity_history,p.fills,start);
 const kpi=(title,value,sub)=>`<div class="paper-stat"><span>${esc(title)}</span><strong>${esc(value)}</strong><small>${esc(sub)}</small></div>`;
 $('paperRisk').innerHTML=kpi('SPY al cierre',cash(benchmark),benchmark==null?'Sin dato':signedPct(100*(benchmark/start-1)))+
  kpi('Cartera vs SPY',benchmark==null?'—':signed(p.closed_equity-benchmark),'Mismo capital y cierre')+
  kpi('Resultado principal',signed(p.core_pnl),'Sin cobertura')+kpi('Cobertura',signed(p.hedge_pnl),'Realizado y abierto')+
  kpi('Rotación bruta',fmt(p.turnover_pct)+'%','Compras + ventas / capital inicial')+kpi('Costos simulados',cash(p.costs),'Acumulados desde v3');
 $('paperCosts').textContent='Desde el '+day(p.since)+' · Comisiones '+cash(p.charges?.commission)+' · Spread estimado '+cash(p.charges?.spread)+' · Deslizamiento '+cash(p.charges?.slippage)+'. Cantidades equivalentes del subyacente en USD.';
 const groups=(p.by_kind||[]).filter(x=>x.count>=Math.max(30,ruleValue('min_cases')||30));
 $('tradeStats').textContent=groups.length?groups.map(x=>x.kind+' · '+x.count+' cierres · '+fmt(x.hit)+'% aciertos · '+signedPct(x.net)+' medio · '+fmt(x.r)+' R').join(' | '):'Se muestra cada estrategia al alcanzar 30 cierres comparables.';
 $('paperPending').innerHTML=(p.pending_orders||[]).map(x=>`<tr><td>${day(x.issued_day)}</td><td>${esc(x.ticker)}</td><td>${x.side==='BUY'?'COMPRA':'VENTA'} · ${tag(x)}</td><td>${esc(x.reason)}</td></tr>`).join('')||no(4,'Sin órdenes pendientes.');
 $('paperPositions').innerHTML=positions.map(x=>`<tr><td>${esc(x.ticker)}<small>${tag(x)}</small></td>
  <td>${precise(x.shares)}</td><td>${cash(x.spent/x.shares)}<small>Costo ${cash(x.spent)}</small></td><td>${cash(x.last_mark)}<small>${day(x.last_mark_day)}</small></td>
  <td>${cash(x.value)}</td><td>${fmt(100*x.value/p.equity)}%</td><td class="${color(x.pnl_usd)}">${signed(x.pnl_usd)} · ${signedPct(x.return_pct)}</td>
  <td>${cash(x.stop_usd)} / ${cash(x.target)}</td><td>${day(x.entry_date)} · ${fmt(x.sessions_held)} r</td></tr>`).join('')||no(9,'Sin posiciones abiertas.');
 $('paperClosed').innerHTML=[...closed].reverse().map(x=>`<tr><td>${esc(x.ticker||x.usa)}</td><td>${smallDay(x.entry_date)} → ${smallDay(x.exit_date)} · ${fmt(x.holding_sessions)} r</td>
  <td>${precise(x.shares)}</td><td>${cash(x.cost_usd)}</td><td>${cash(x.proceeds_usd)}</td><td class="${color(x.pnl_usd)}">${signed(x.pnl_usd)} · ${signedPct(x.return_pct)}${x.r==null?'':' · '+fmt(x.r)+' R'}</td><td>${tag(x)} · ${esc(x.reason)}</td></tr>`).join('')||no(7,'Sin salidas registradas.');
 $('paperFills').innerHTML=[...(p.fills||[])].reverse().map(x=>{
  const time=x.at||x.timestamp;
  const date=time&&/^\d{4}-\d\d-\d\dT/.test(time)?argTime(time):day(x.date)+(time?' · '+time:'');
  return `<tr><td>${esc(date)}</td><td>${esc(x.ticker||x.usa)}</td><td>${esc(x.action)} · ${tag(x)}</td><td>${precise(x.shares)}</td><td>${cash(x.price_usd)}</td><td>${cash(x.amount_usd)}</td><td>${esc(x.reason)}</td></tr>`;
 }).join('')||no(7,'Sin operaciones registradas.');
}
// One atomic refresh per page, with independent source status.
let sourceStates={};
let refreshInFlight=false,lastChecked=null,refreshError='';
const argTime=value=>new Date(value).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires',dateStyle:'short',timeStyle:'short',hour12:false});
function scheduledSlots(now=new Date()){
 // Argentina uses UTC-3; cron uses the matching IANA timezone.
 const local=new Date(now.getTime()-3*3600000),slots=[];
 const midnight=Date.UTC(local.getUTCFullYear(),local.getUTCMonth(),local.getUTCDate())+3*3600000;
 for(let offset=-7;offset<=7;offset++){
  const day=new Date(midnight+offset*86400000),weekday=day.getUTCDay();
  if(weekday===0||weekday===6)continue;
  slots.push(day.getTime()+(13*60+3)*60000,day.getTime()+(18*60+5)*60000);
 }
 return {previous:slots.filter(t=>t<=now.getTime()).at(-1),next:slots.find(t=>t>now.getTime())};
}

function renderRefreshStatus(){
 const {previous,next}=scheduledSlots(),stamp=Date.parse(dataset?.meta?.generated_at_utc||'');
 const overdue=Number.isFinite(stamp)&&stamp<previous&&Date.now()-previous>15*60000;
 $('refreshStatus').textContent=(refreshError?'Revisá las fuentes · '+refreshError+'. ':overdue?'Publicación demorada. ':'')+
  (lastChecked?'Consulta web '+argTime(lastChecked)+' ARG. ':'')+'Próximo inicio previsto '+argTime(next)+' ARG. GitHub puede demorarse.';
}

async function readJson(file){
 const controller=new AbortController();
 const timer=setTimeout(()=>controller.abort(),10000);
 try{
   const r=await fetch(file+'?t='+Date.now(),{cache:'no-store',signal:controller.signal});
   if(!r.ok)throw new Error('HTTP '+r.status);
   return await r.json();
 }catch(e){
   throw controller.signal.aborted?new Error('tiempo agotado (10 s)'):e;
 }finally{clearTimeout(timer);}
}
async function loadRadar(){
 const j=await readJson('./data.json');
 if(!j?.meta?.snapshot_id||!Array.isArray(j.assets)||!j.assets.length||!Array.isArray(j.sectors)||
  !j.meta.rules||!j.assets.every(x=>x?.ticker&&('score_decision' in x)&&
   (x.score_decision===null||Number.isFinite(x.score_decision))))throw new Error('Radar inválido');
 return j;
}
async function loadPaper(){
 const j=await readJson('./paper.json');
 if(j.is_simulated!==true||j.initial_capital!==2000||!j.snapshot_id||!Number.isFinite(j.equity)||
   !Number.isFinite(j.cash)||!['positions','equity_history','pending_orders','closed_trades','fills'].every(k=>Array.isArray(j[k])))throw new Error('Cartera inválida');
 return j;
}
async function load({silent=false}={}){
 if(refreshInFlight)return;
 refreshInFlight=true;
 const btn=$('refreshButton');
 btn.disabled=true;btn.textContent='Actualizando…';
 if(!dataset)dataset=baseline();
 if(!silent)document.querySelector('main').setAttribute('aria-busy','true');
 try{
  const [radar,ledger]=await Promise.allSettled([loadRadar(),loadPaper()]);
  const errors=[];
  for(const [source,r] of [['Radar',radar],['Cartera',ledger]]){
    sourceStates[source]=r.status==='fulfilled'?'OK':'Error · '+r.reason.message;
    if(r.status==='rejected')errors.push(source+' · '+r.reason.message);
  }
  const id=dataset.meta.snapshot_id;
  if(radar.value&&ledger.value&&radar.value.meta.snapshot_id!==ledger.value.snapshot_id){
   errors.push('Publicación en curso, cortes distintos');
   if(!id)dataset=radar.value;
   sourceStates.Cartera='Esperando corte compatible';
  }else{
   if(radar.value)dataset=radar.value;
   if(ledger.value)paper=ledger.value;
  }
  refreshError=errors.join(' · ');
  applyRules();fillFilters();renderHeader();renderTop5();renderAssets();renderRebounds();renderSectors();renderTracked();renderPaper();
  if(id!==dataset.meta.snapshot_id&&selected&&$('detailModal').open)openDetails(selected.type,selected.key);
 }catch(e){
   refreshError=e.message;
   $('criticalBanner').textContent='No se pudo presentar este corte · '+refreshError;
 }finally{
  lastChecked=new Date();refreshInFlight=false;
  btn.disabled=false;btn.textContent='↻ Actualizar';
  document.body.classList.remove('is-loading');document.querySelector('main').setAttribute('aria-busy','false');
  renderRefreshStatus();
 }
}
for(const el of document.querySelectorAll('.tab'))el.onclick=()=>setTab(el.dataset.tab);
$('refreshButton').onclick=()=>load();
$('liquidOnly').onchange=renderAssets;
for(const id of ['searchInput','sectorFilter','signalFilter','sortFilter'])$(id).addEventListener(id==='searchInput'?'input':'change',renderAssets);
$('detailModal').addEventListener('close',()=>{chartRequest++;scoreRequest++;});
$('modalClose').onclick=()=>$('detailModal').close();$('detailModal').addEventListener('click',e=>{if(e.target===$('detailModal'))$('detailModal').close()});
load();
// Poll publication, not prices: this never submits or accelerates simulated orders.
setInterval(()=>{renderRefreshStatus();if(!document.hidden)load({silent:true});},60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)load({silent:true});});
window.addEventListener('online',()=>load({silent:true}));
