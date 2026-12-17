'use strict';
const $ = id => document.getElementById(id);
const bands = ['Sequía', 'Ajuste', 'Neutral', 'Expansión', 'Inundación'];
const ranges = ['< 20', '20 a <40', '40 a <60', '60 a 80', '> 80'];
const colors = ['#f59653','#f2c75e','#a8bfb8','#59d0b4','#76acfa'];
const symbols = ['XLP','XLU','XLV','ARKK','IWM','IBIT','EEM','ILF'];
const esc = v => String(v ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch]);
const fmt = (v, n=1, sign=false) => Number.isFinite(v) ? ((Math.abs(v) < .5*10**-n ? 0 : v)
  .toLocaleString('es-AR',{minimumFractionDigits:n,maximumFractionDigits:n,signDisplay:sign?'exceptZero':'auto'})).replace('-', '−') : '—';
const signed = (v,n=1) => fmt(v,n,true);
const tone = x => x > 0 ? 'up' : x < 0 ? 'down' : '';
const date = (d, year=true) => d ? new Date(d.slice(0,10)+'T12:00:00Z').toLocaleDateString('es-AR',
  {day:'2-digit',month:'short',year:year?'numeric':undefined,timeZone:'UTC'}).replaceAll(' de ',' ') : 'Sin corte';
const time = d => d ? new Date(d).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires',
  day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})+' ARG' : 'Sin hora informada';
const age = d => d ? (Date.now() - Date.parse(d))/86400000 : Infinity;
const stat = (label,value,hint='') => `<div class="stat"><small>${label}</small><strong>${value}</strong>${hint?`<small>${hint}</small>`:''}</div>`;
const title = (name, actions='') => `<div class="head"><h2>${name}</h2>${actions}</div>`;
const tabs = (id,labels,at) => `<div class="tabs" id="${id}">${labels.map((t,i)=>`<button type="button" aria-pressed="${i===at}">${t}</button>`).join('')}</div>`;
const bind = (id,render) => $(id).querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{
  render(i); $(id).querySelectorAll('button')[i].focus({preventScroll:true});
});
const table = (head,rows) => `<div class="scroll" tabindex="0"><table><thead><tr>${head.map(s=>`<th scope="col">${s}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
const state = {};
function stale(key) {
  const status = state.estado?.modules?.[key], d=state[key];
  const expired = age(state.estado?.checked)>4 || age(d?.generated)>4;
  const maxDays = {agenda:35,bonos_ia:7,liquidez:5,fuerza:5,dxy:5,curvas:7};
  return status?.stale || expired || (d?.date && age(d.date)>maxDays[key]) || state.estado?.offline;
}
function stamp(key,source) {
  const d=state[key], status=state.estado?.modules?.[key];
  const issue=status?.issues?.length?' · '+esc([...new Set(status.issues)].join(', ')):'';
  const flag=!d || !d.date ? 'Pendiente' : stale(key)?'Desactualizado':'';
  return `<span class="meta ${flag?'warn':''}">${flag?'<b>'+flag+'</b> · ':''}${source} · ${date(d?.date)}${issue}</span>`;
}
const empty = (key,source) => `<div class="empty">Sin un corte válido disponible.<br>${stamp(key,source)}</div>`;
function renderLevel() {
  const m=state.liquidez;
  $('mainStamp').innerHTML=stamp('liquidez','FRED · BCE · BoJ · Eastmoney · Yahoo');
  if (!m) {
    $('gauge').innerHTML=title('Medidor de liquidez')+empty('liquidez','Series del modelo');
    $('drivers').innerHTML=title('Qué mueve el nivel ahora')+empty('liquidez','Aportes');
    return;
  }
  const c=colors[m.band];
  document.documentElement.style.setProperty('--regime',c);
  $('stats').innerHTML=stat('Puntaje',fmt(m.score))+stat('Régimen',esc(m.name))+
    stat('Al próximo régimen',m.next?signed(m.distance)+' <i>pts</i>':'Banda máxima')+
    stat('A neutral',signed(m.neutral)+' <i>pts</i>');
  const legend=bands.map((name,i)=>`<div class="${i===m.band?'selected':''}"><span style="--color:${colors[i]}">${name}</span><b>${esc(ranges[i])}</b></div>`).reverse().join('');
  const fill=m.score*3.1, y=320-fill;
  const scale=Array.from({length:6},(_,i)=>`<text x="31" y="${324-i*62}" text-anchor="end">${20*i}</text><path d="M36 ${320-i*62}h7" stroke="#799188"/>`).join('');
  const tank=bands.map((b,i)=>`<rect x="48" width="106" height="62" y="${258-62*i}" fill="${colors[i]}" fill-opacity=".19" stroke="#13231e"/>`).join('');
  $('gauge').innerHTML=`<div class="meter">
    <svg viewBox="0 0 167 330" role="img" aria-label="${esc(m.name)} · ${fmt(m.score)} sobre 100">
      <defs><clipPath id="tank"><rect x="48" y="10" width="106" height="310" rx="11"/></clipPath></defs>
      ${scale}<g clip-path="url(#tank)">${tank}
      <path fill="${c}" opacity=".78" d="M48 ${y} q13 -4 27 0 t27 0 t27 0 t27 0 V320 H48Z"/></g>
      <rect x="48" y="10" width="106" height="310" rx="11" stroke="#527267" fill="none" stroke-width="2"/>
      <path d="M42 ${y}H158" stroke="white" stroke-width="1.6" stroke-dasharray="2 2"/>
      <path d="M155 ${y-5}l10 5 -10 5Z" fill="white"/>
    </svg>
    <div class="reading"><strong>${fmt(m.score)}</strong><h2>${esc(m.name)}${m.band===2?'':' de liquidez'}</h2>
    <p>${m.next?fmt(m.distance)+' pts hasta '+esc(m.next):'Banda de liquidez más alta'}</p>
    <div class="mono">Sin fondeo ${fmt(m.before)} · fondeo ${signed(m.penalty)} pts</div>
    <div class="legend">${legend}</div></div></div>
    <div class="foot">${stamp('liquidez','Modelo de liquidez')}</div>`;
  drivers(0);
}
function drivers(mode) {
  const m=state.liquidez, key=mode?'z':'pts';
  const rows=[...m.contributions].sort((a,b)=>a[key]-b[key]);
  const max=Math.max(.01,...rows.map(r=>Math.abs(r[key])));
  $('drivers').innerHTML=title('Qué mueve el nivel ahora',tabs('units',['Puntos','Z'],mode))+
    '<div class="drivers">'+rows.map(r=>`<div class="driver">
      <span>${esc(r.name)}</span><div class="track"><i class="${tone(r[key])}"
      style="width:${Math.abs(r[key])/max*49}%;${r[key]<0?'right':'left'}:50%"></i></div>
      <b class="${tone(r[key])}">${signed(r[key],2)}</b></div>`).join('')+'</div>'+
    `<div class="foot">${mode?'Aportes ponderados antes de aplicar Φ.':'Desde 50 puntos, cada barra suma o resta al puntaje.'}<br>${stamp('liquidez','Modelo de liquidez')}</div>`;
  bind('units',drivers);
}
function sources() {
  const m=state.liquidez;
  const data={...state.estado?.sources,...m?.sources};
  const weights=m?m.contributions.filter(r=>r.id in m.weights).map(r=>esc(r.name)+' '+fmt(m.weights[r.id]*100,0)+'%').join(' · '):'';
  $('sources').querySelector('div').innerHTML=`<p>Se normalizan los cambios a 13 semanas de la liquidez neta, M2 global y dólar amplio, y los niveles de estrés. El DXY, las curvas y los bonos IA quedan fuera del puntaje.</p>
    ${m?`<p>${weights}.</p><p>Tipos de cambio del ${date(m.fx_date)}. Último mes común de M2 ${esc(m.month)}. El fondeo resta hasta ${fmt(m.funding.sofr_cap_z,2)} z por SOFR y hasta ${fmt(m.funding.reserve_cap)} puntos por reservas.</p>`:''}
    ${table(['Serie','Fuente','Último dato'],Object.entries(data).map(([k,v])=>`<tr><th>${esc(k)}</th><td>${esc(v.source||'Sin descarga')}${v.fallback?' · respaldo':''}</td><td>${date(v.last)}</td></tr>`).join(''))}
    <p><a href="https://github.com/Nico199723/radar-cedears/blob/main/LIQUIDEZ.md">Ver fórmulas, fuentes y guía de carga ↗</a></p>`;
}

// Una escala horizontal por sesión. DXY y RSI comparten puntero y selección.
function chart(id, rows, labels, color, style='price') {
  if (!rows.length) return '';
  const w=1000, h=style==='price'?206:114, left=6, right=994;
  const vals=rows.map(r=>r[1]), min=Math.min(...vals), max=Math.max(...vals);
  const pad=(max-min)*.08 || 1, lo=style==='price'?min-pad:0, hi=style==='price'?max+pad:100;
  const x=i=>left+(right-left)*i/Math.max(rows.length-1,1), y=v=>h*(hi-v)/(hi-lo);
  const d=rows.map((r,i)=>(i?'L':'M')+x(i).toFixed(1)+' '+y(r[1]).toFixed(2)).join(' ');
  const box=(a,b,c)=>`<rect x="0" width="1000" y="${y(b)}" height="${y(a)-y(b)}" fill="${c}" opacity=".105"/>`;
  const bg=style==='score'?colors.map((c,i)=>box(i*20,i*20+20,c)).join(''):
    style==='rsi'?box(0,30,'#68dab2')+box(70,100,'#ff7475'):
    `<defs><linearGradient id="area" x2="0" y2="1"><stop stop-color="${color}" stop-opacity=".27"/><stop offset="1" stop-color="${color}" stop-opacity=".01"/></linearGradient></defs><path d="${d}V${h} H${left}Z" fill="url(#area)"/>`;
  const ticks=style==='price'?[max,(min+max)/2,min]:style==='rsi'?[70,30]:[80,60,40,20];
  const grid=ticks.map(t=>`<path d="M0 ${y(t)}H1000" stroke="#9bb7b0" opacity=".33" stroke-dasharray="4 5"/>`).join('');
  const axis=ticks.map(t=>`<span style="top:${y(t)/h*100}%">${fmt(t,style==='price'?2:0)}</span>`).join('');
  const i=rows.length-1;
  const ticksX=labels?'<div class="xaxis">'+[0,.25,.5,.75,1].map(t=>`<span>${date(rows[Math.round(i*t)][0],false)}</span>`).join('')+'</div>':'';
  return `<div class="plot ${style}" id="${id}" tabindex="0" role="img" aria-label="Serie de ${id}. ${date(rows[0][0])} a ${date(rows[i][0])}. Último dato ${fmt(vals[i],2)}. Usá las flechas para recorrer fechas.">
    <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
    ${bg}${grid}<path fill="none" d="${d}" stroke="${color}" stroke-width="2.3" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>
    <div class="yaxis">${axis}</div><i hidden></i><output hidden></output></div>${ticksX}`;
}
function cursor(ids,rows) {
  const plots=ids.map($);
  let pos=rows.length-1;
  function show(index) {
    pos=Math.max(0,Math.min(rows.length-1,index));
    const pct=.6+98.8*pos/Math.max(1,rows.length-1);
    plots.forEach((p,i)=>{
      const line=p.querySelector('i'),out=p.querySelector('output');
      line.hidden=out.hidden=false;
      line.style.left=pct+'%';
      out.style.left=Math.min(100,Math.max(0,pct))+'%';
      out.style.transform='translateX(-'+pct+'%)';
      out.textContent=date(rows[pos][0],false)+' · '+fmt(rows[pos][i+1],2);
    });
  }
  for (const p of plots) {
    p.onpointermove=p.onpointerdown=e=>{
      const r=p.getBoundingClientRect();
      show(Math.round(((e.clientX-r.left)/r.width-.006)/.988*(rows.length-1)));
    };
    p.onblur=p.onpointerleave=()=>plots.forEach(t=>t.querySelectorAll('i,output').forEach(el=>el.hidden=true));
    p.onkeydown=e=>{
      if (['ArrowLeft','ArrowRight'].includes(e.key)) {
        e.preventDefault();show(pos+(e.key==='ArrowLeft'?-1:1));
      }
    };
  }
}
function renderDollar(n=3) {
  const d=state.dxy;
  const heading='DXY · Índice dólar';
  if (!d) { $('dxy').innerHTML=title(heading)+empty('dxy','Yahoo Finance · DX-Y.NYB'); return; }
  const dt=new Date(d.date+'T00:00:00Z'), day=dt.getUTCDate();
  dt.setUTCDate(1);dt.setUTCMonth(dt.getUTCMonth()-[1,3,6,12][n]);
  dt.setUTCDate(Math.min(day,new Date(Date.UTC(dt.getUTCFullYear(),dt.getUTCMonth()+1,0)).getUTCDate()));
  const rows=d.history.filter(r=>r[0]>=dt.toISOString().slice(0,10));
  const badge=(label,v)=>`<span class="change ${tone(v)}">${v>0?'↑':v<0?'↓':'→'} ${signed(v,2)}% <i>${label}</i></span>`;
  const signal=d.rsi>=70?'Sobrecomprado':d.rsi<=30?'Sobrevendido':'Neutral';
  $('dxy').innerHTML=title(heading,tabs('ranges',['1M','3M','6M','1A'],n))+
    `<div class="quote"><strong>${fmt(d.price,2)}</strong>${badge('día',d.day)}${badge('semana',d.week)}</div>
    <div class="stamp">${stamp('dxy','Yahoo Finance · DX-Y.NYB')} · ${time(d.quoted_at)}</div>
    ${chart('precio',rows,false,'#65d6ba')}
    <div class="rsiLabel">RSI (14) · Wilder <b class="${d.rsi>=70?'down':d.rsi<=30?'up':''}">${fmt(d.rsi)} · ${signal}</b></div>
    ${chart('rsi',rows.map(r=>[r[0],r[2]]),true,'#bbadff','rsi')}
    <div class="foot">Corte diario · El modelo de liquidez usa el dólar amplio de la Fed (DTWEXBGS).</div>`;
  bind('ranges',renderDollar);cursor(['precio','rsi'],rows);
}

function renderRegime(view=1) {
  const m=state.liquidez, r=state.radar, s=state.fuerza, box=$('regimen');
  const head=title('Régimen de mercado',tabs('regtabs',['Índices','Liquidez'],view));
  if (!view) {
    const a=r?.macro;
    box.innerHTML=head+(a?.spy&&a?.qqq?`
      <h3 class="macro">${esc(a.state)}</h3>
      ${table(['Activo','Último USD','SMA 50','SMA 200','vs. SMA 50','Corte'],['spy','qqq'].map(k=>{
        const v=a[k],p=v.ma50&&v.price?100*(v.price/v.ma50-1):null;
        return `<tr><th>${k.toUpperCase()}</th><td>${fmt(v.price,2)}</td><td>${fmt(v.ma50,2)}</td><td>${fmt(v.ma200,2)}</td><td class="${tone(p)}">${signed(p)}%</td><td>${date(v.date)}</td></tr>`;
      }).join(''))}
      <p class="mono">VIX ${fmt(a.vix,2)} · ${esc(a.reason)}</p>
      <div class="foot">Radar CEDEARs · Yahoo Finance · ${time(r.meta.completed_at_utc)} ${age(r.meta.completed_at_utc)>1.5?' · Desactualizado':''}</div>`:'<p class="empty">El radar todavía no publicó el corte de SPY y QQQ.</p>');
  } else if (!m) {
    box.innerHTML=head+empty('liquidez','Modelo de liquidez');
  } else {
    const u=m.units;
    const block=(id,label,text)=>{
      const z=m.blocks[id].z;
      return `<div class="block"><div><strong>${label}</strong><b class="${tone(z)}">${z>0?'A favor':z<0?'En contra':'Neutral'} · z ${signed(z,2)}</b></div><p>${text}</p></div>`;
    };
    const comparison=(n,p)=>`<span>Hace ${n} sem. <b title="${date(p?.date)}">${p?fmt(p.score)+' ('+signed(m.score-p.score)+')':'—'}</b></span>`;
    const neutral=m.band===2, dry=m.band<2;
    const read=[
      'Con liquidez escasa, consumo básico, servicios públicos y salud suelen resistir mejor. El crédito caro presiona a las empresas que necesitan financiarse.',
      'En ajuste, los sectores defensivos suelen aguantar mejor. Las empresas chicas y las apuestas de crecimiento son más sensibles al costo del crédito.',
      'En zona neutral, la liquidez da poca ventaja por sí sola. Compará la fortaleza de cada grupo frente al S&P 500.',
      'En expansión, el crédito más accesible suele favorecer a empresas chicas y emergentes. Las defensivas pueden quedar rezagadas frente al mercado.',
      'La liquidez abundante suele favorecer activos de mayor riesgo. Si el fondeo se encarece, esos activos también pueden revertir más rápido.'
    ][m.band];
    const chips=(group,n)=>`<div><small>${n}</small><div class="chips">${group.map(k=>{
      const a=s?.values?.[k],old=state.estado?.modules?.fuerza?.issues?.includes(k);
      return `<span title="${date(a?.date)} · Retorno del ratio ${signed(a?.excess,2)}%">${k} <b class="${old?'warn':tone(a?.rs-50)}">RS ${fmt(a?.rs,0)}${old?'*':''}</b></span>`;
    }).join('')}</div></div>`;
    const rows=m.history.map(h=>[h.date,h.score]),partial=m.history.some(h=>h.weeks<155);
    box.innerHTML=head+`<div class="summary">
      <div class="compact"><strong>${fmt(m.score)}</strong><h3>${esc(m.name)}</h3>
        <p>${m.next?signed(m.distance)+' pts a '+esc(m.next):'Banda máxima'} · ${signed(m.neutral)} pts a neutral</p>
        <div class="compare">${comparison(4,m.ago4)}${comparison(13,m.ago13)}</div>
        <div class="scale"><i style="left:${m.score}%"></i></div>
        <div class="labels"><span>0</span><span>20</span><span>40</span><span>60</span><span>80</span><span>100</span></div>
      </div>
      <div class="blocks">${block('flow','Flujo de dinero',`Fed neta ${signed(u.net)}% · M2 de 4 economías ${signed(u.m2)}% · dólar ${signed(u.usd)}% a 13 sem.`)}
      ${block('risk','Clima de riesgo',`Spread HY ${fmt(u.hy,2)}% · VIX ${fmt(u.vix)} · NFCI ${signed(u.nfci,2)}`)}
      ${block('funding','Caja de los bancos',`SOFR − IORB ${signed(u.sofr)} pb · reservas US$${fmt(u.reserves,0)} mil M · colchón ${fmt(u.cushion,2)}% · ${signed(m.penalty)} pts`)}</div>
      </div>
      <div class="read"><strong>${read}</strong><div class="groups">
        ${chips(symbols.slice(0,3),neutral?'Defensivos':dry?'Suelen resistir mejor':'Pueden rezagarse')}
        ${chips(symbols.slice(3),neutral?'Sensibles al riesgo':dry?'Suelen sufrir más':'Suelen beneficiarse')}</div>
        <div class="meta">RS 0–100 · Percentil del rendimiento relativo a SPY a 13 semanas, sobre el último año. ${stamp('fuerza','Yahoo Finance')}</div>
      </div>
      <div class="caption">Último año · Puntaje de liquidez</div>
      ${chart('puntaje',rows,true,colors[m.band],'score')}
      <div class="foot">${stamp('liquidez','Modelo de liquidez')} · Contexto, no recomendación de inversión.${partial?' Algunas semanas usan menos de 3 años por el historial disponible de ICE.':''}</div>`;
    cursor(['puntaje'],rows);
  }
  bind('regtabs',renderRegime);
}
function rateChart(c) {
  if (!c.prior_rates) return '';
  const lines=[Object.values(c.rates),c.prior_rates['1'],c.prior_rates['13']];
  const min=Math.min(...lines.flat()), range=Math.max(.05,Math.max(...lines.flat())-min);
  const palette=['#67d7b8','#f0c16f','#9aacf1'], labels=['Último','1 semana','13 semanas'];
  const x=i=>60+100*i, y=v=>175-(v-min)*150/range;
  const grid=[0,.25,.5,.75,1].map(n=>`<path d="M53 ${y(min+n*range)}H480" stroke="#2c403a"/>
    <text x="43" y="${y(min+n*range)+4}" text-anchor="end">${fmt(min+n*range,2)}</text>`).join('');
  const axis=Object.keys(c.rates).map((t,i)=>`<text x="${x(i)}" y="197" text-anchor="middle">${esc(t)}</text>`).join('');
  const plots=lines.map((line,j)=>`<g stroke="${palette[j]}" fill="${palette[j]}"><polyline
    points="${line.map((v,i)=>x(i)+','+y(v)).join(' ')}" fill="none" stroke-width="${j===0?3:1.5}" stroke-dasharray="${j===0?'none':'5 4'}"/>
    ${line.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="3.5"><title>${labels[j]} · ${fmt(v,2)}%</title></circle>`).join('')}</g>`).reverse().join('');
  return `<div class="caption">Estructura de tasas por plazo · %</div>
    <div class="curvekey">${labels.map((l,i)=>`<span style="color:${palette[i]}">● ${l}</span>`).join('')}</div>
    <svg class="curve" viewBox="0 0 500 210" role="img" aria-label="Tasas de tres meses a treinta años en tres fechas">${grid}${axis}${plots}</svg>`;
}
function renderCurves() {
  const c=state.curvas, head=title('Curvas del Tesoro');
  const source=[...new Set(Object.values(c?.sources||{}).map(s=>s.source))].map(esc).join(' / ');
  $('curvas').innerHTML=head+(c?`
    <div class="stamp">${stamp('curvas',source||'Tesoro de EE. UU. · FRED')}</div>
    ${table(['Spread','Nivel','1 sem.','13 sem.','Estado'],c.rows.map(r=>`<tr>
      <th>${esc(r.name)}</th><td class="${r.level<0?'down':''}"><b>${signed(r.level,0)} pb</b></td>
      <td>${signed(r.week,0)}</td><td>${signed(r.quarter,0)}</td>
      <td class="wrap ${r.level<0?'down':''}">${esc(r.state)} ${date(r.since)}</td></tr>`).join(''))}
    <div class="caption">Tasas del día</div>
    <div class="rates">${Object.entries(c.rates).map(([k,v])=>`<div><small>${esc(k)}</small><b>${fmt(v,2)}%</b></div>`).join('')}</div>
    ${rateChart(c)}
    <div class="foot">Las variaciones se expresan en puntos básicos (pb) frente al cierre disponible a 7 y 91 días. Las curvas no entran al puntaje.</div>`:empty('curvas','Tesoro de EE. UU. · FRED'));
}
function renderAgenda() {
  const a=state.agenda, m=state.liquidez, head=title('Agenda de liquidez · Fed y Tesoro');
  if(!a){$('agenda').innerHTML=head+empty('agenda','Fed · Tesoro');return;}
  const fund=m?.funding, pct=m?.units.cushion;
  const tr=e=>{
    const usd=e.impacto_usd,official=e.estado==='Verificado'||e.estado==='Fecha oficial';
    const link=e.url.startsWith('https://')?`<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.fuente)} ↗</a>`:esc(e.fuente);
    const spansYear=e.fin&&e.fin.slice(0,4)!==e.fecha.slice(0,4);
    return `<tr><th>${date(e.fecha,!!spansYear)}${e.fin?' →<br>'+date(e.fin,!!spansYear):''}${spansYear?'':'<small>'+esc(e.fecha.slice(0,4))+'</small>'}</th>
      <td class="event">${esc(e.evento)}${e.nota?'<details><summary>Supuesto</summary><small>'+esc(e.nota)+'</small></details>':''}</td>
      <td class="${tone(usd)}">${usd===null?'—':signed(usd/1e6,0)+' M'}</td>
      <td title="Efecto hasta ${date(e.vence)}">${fmt(e.score)}</td>
      <td class="wrap"><span class="${official?'up':'warn'}">${esc(e.estado)}</span><small>${link}</small></td></tr>`;
  };
  const rows=a.rows.filter(r=>age(r.vence)<1), past=a.rows.filter(r=>age(r.vence)>=1);
  const headings=['Fecha','Evento','Liquidez neta USD','Score si se cumple','Estado'];
  $('agenda').innerHTML=head+`<div class="stamp">${stamp('agenda','Fed · Tesoro')}</div>
    ${rows.length?table(headings,rows.map(tr).join('')):'<p>No hay eventos activos o próximos.</p>'}
    ${past.length?`<details><summary>Eventos vencidos (${past.length})</summary>${table(headings,past.map(tr).join(''))}</details>`:''}
    <div class="foot">Escenarios individuales sobre ${fmt(a.base)} del ${date(a.base_date)}. Cada US$100.000 M netos suma unos ${fmt(a.factor,0)} pts por ${a.weeks} semanas. No se suman al puntaje observado. Un guion indica impacto sin cuantificar o puntaje pendiente.
    ${m?`<p>Colchón <b class="${pct<fund.reserve_threshold_pct?'down':'up'}">${fmt(pct,2)}%</b> · umbral ${fmt(fund.reserve_threshold_pct,0)}%. Cada punto porcentual faltante cuesta ${fmt(fund.points_per_pp)} pts, con tope de ${fmt(fund.reserve_cap)}.</p>`:''}</div>`;
}

function renderBonds() {
  const b=state.bonos_ia, basket=$('bondBasket');
  const head=`<div class="head"><h3>Canasta del radar · 24 bonos</h3>${stamp('bonos_ia','FINRA TRACE · Carga manual')}</div>`;
  const foot=`<div class="foot">Promedios simples en pb, sin ponderar por emisión ni plazo. Solo se comparan bonos con ambos datos. Un cambio de 0 en un bono ilíquido puede significar que no operó.
    <a href="https://github.com/Nico199723/radar-cedears/blob/main/data/bonos_ia.csv">Ver planilla ↗</a> · <a href="https://github.com/Nico199723/radar-cedears/blob/main/LIQUIDEZ.md#bonos">Cómo cargarla ↗</a></div>`;
  if(!b){basket.innerHTML=head+'<p class="empty">No se pudo leer la canasta del radar.</p>'+foot;return;}
  const t=b.total,f=b.farthest;
  const noData=!t.covered && !t.base_n && !t.prev_n;
  const stats=stat('Spread medio vs. base',signed(t.delta)+' pb','Mediana '+signed(b.median)+' pb')+
    stat('Vs. corte anterior',signed(t.day)+' pb',t.day_n+' pares · '+b.no_trade+' sin operar')+
    stat('Bonos más anchos',t.day_n?b.wider+' de '+t.day_n:'—',b.flat+' sin cambio · '+b.tighter+' más ajustados')+
    stat('Más lejos de la base',esc(f?.name||'—'),f?signed(f.delta)+' pb · spread '+fmt(f.last)+' pb':'Sin comparaciones');
  const columns=['Grupo','Base '+date(b.base_date,false),b.previous?'Previo '+date(b.previous,false):'Cierre previo',b.date?'Corte '+date(b.date,false):'Último corte','vs. base','vs. previo'];
  const line=(g,i)=>`<tr><th>${g.name?`<i class="dot" style="background:var(--g${i})"></i>${esc(g.name)}`:'Total de la canasta'} <small>${g.covered}/${g.count}</small></th>
    ${['base','prev','last','delta','day'].map((k,j)=>`<td class="${j>2?tone(-g[k]):''}" title="${g[k+'_n']} bonos">${j>2?signed(g[k]):fmt(g[k])}</td>`).join('')}</tr>`;
  const max=Math.max(1,...b.bonds.flatMap(x=>[Math.abs(x.delta||0),Math.abs(x.day||0)]));
  const widths=b.bonds.some(x=>x.delta<0||x.day<0);
  const bar=(v,color)=>v==null?'':`<i style="${v<0?'right':'left'}:${widths?50:0}%;width:${Math.abs(v)/max*(widths?50:100)}%;background:${color}"></i>`;
  const groups=b.groups.map((g,i)=>`<div class="bondGroup" style="--group:var(--g${i})"><small>${esc(g.name)}</small>`+
    b.bonds.filter(v=>v.key===g.key).map(v=>noData?`<span class="bond">${esc(v.name)}</span>`:`<div class="bond"><span>${esc(v.name)}</span>
      <div class="bondTracks ${widths?'split':''}"><div>${bar(v.delta,'var(--group)')}</div><div>${bar(v.day,v.day>0?'var(--red)':'var(--green)')}</div></div>
      <b>${signed(v.delta)} pb</b><b class="${tone(-v.day)}">${v.traded==='no'?'Sin rueda':'Hoy '+signed(v.day)}</b></div>`).join('')+'</div>').join('');
  basket.innerHTML=head+(noData
    ? `<details><summary>Ver bonos por grupo · Sin spreads cargados</summary><div class="bondList">${groups}</div></details>`
    : '<div class="stats">'+stats+'</div>'+table(columns,b.groups.map(line).join('')+line(t))+
      `<details open><summary>Los 24 bonos · Cambio desde la base y cambio del día</summary>${groups}</details>`
  )+foot;
}
async function read(url) {
  try {
    const response=await fetch(url,{cache:'no-store'});
    if(!response.ok)return null;
    return await response.json();
  } catch {return null;}
}
async function init() {
  state.estado=await read('../data/estado.json');
  await Promise.all(['liquidez','curvas','dxy','agenda','bonos_ia','fuerza','radar'].map(async k=>{
    if (state.estado?.modules?.[k]?.available===false) return;
    const file=await read(k==='radar'?'../data.json':'../data/'+k+'.json');
    if(k==='radar'||(file?.module===k&&file.version===1)) state[k]=file;
  }));
  $('clock').textContent=state.estado?'Actualización · '+time(state.estado.checked):'Sin actualización';
  if(!state.estado||age(state.estado.checked)>4||state.estado.offline)
    $('status').innerHTML='<p class="notice">No hay una actualización reciente. Revisá el corte de cada módulo.</p>';
  for (const [id,render] of Object.entries({gauge:renderLevel,sources,regimen:renderRegime,dxy:renderDollar,
      agenda:renderAgenda,curvas:renderCurves,bondBasket:renderBonds})) {
    try { render(); } catch (err) {$(id).textContent='No se pudo leer este módulo.';console.error(id,err);}
  }
  const hash=location.hash.slice(1);
  if(hash&&$(hash)) $(hash).scrollIntoView();
}
const links=[...document.querySelectorAll('nav a')];
function highlight(){
  const active=links.filter(a=>$(a.hash.slice(1)).getBoundingClientRect().top<125).pop()||links[0];
  for(const a of links) {
    if (a===active) a.setAttribute('aria-current','location');
    else a.removeAttribute('aria-current');
  }
}
window.addEventListener('scroll', highlight, {passive:true});
init().then(highlight);
