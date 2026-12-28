const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('docs/app.js','utf8');
const fixture={is_simulated:true,initial_capital_usd:2000,equity_usd:1996.06,cash_usd:1896.06,return_pct:-.197,
 realized_pnl_usd:-2,max_drawdown_pct:-.197,closed_count:1,partial_exit_count:1,win_rate_pct:0,last_closed_session:'2026-11-19',
 equity_history:[{date:'2026-11-16',equity:2000,cash:2000},{date:'2026-11-17',equity:1999.2,cash:1899.2},{date:'2026-11-18',equity:1997.8,cash:1897.8},{date:'2026-11-19',equity:1996.06,cash:1896.06}],
 open_positions:[{ticker:'AAA',usa:'AAA',sector:'Tech',entry_date:'2026-11-17',shares:2,avg_cost_usd:51.0,last_price_usd:50,market_value_usd:100,unrealized_usd:-2,stop_usd:47,stop_pct:8,risk_mode:'NORMAL',sessions_held:2}],
 closed_trades:[{usa:'BBB',entry_date:'2026-11-17',exit_date:'2026-11-19',holding_sessions:2,shares:1.5,cost_usd:90,exit_usd:59,pnl_usd:-1.5,return_pct:-1.667,partial:false,exit_fraction_pct:100,reason:'SALIR <img src=x>'}],
 fills:[{date:'2026-11-17',usa:'AAA',action:'COMPRA 1/3',price_usd:51,shares:2,amount_usd:102,reason:'COMPRA 1/3'},
 {date:'2026-11-18',usa:'BBB',action:'VENTA PARCIAL',price_usd:59,shares:.5,amount_usd:29.5,reason:'REDUCIR'},
 {date:'2026-11-19',usa:'BBB',action:'STOP LOSS',price_usd:59,shares:1,amount_usd:59,reason:'STOP'}],
 pending_orders:[{side:'BUY',usa:'CCC',ticker:'CCC',tranche:2,budget:250,issued_day:'2026-11-19',reason:'AGREGAR TRAMO <script>'},
 {side:'SELL',usa:'AAA',ticker:'AAA',fraction:.5,issued_day:'2026-11-19',reason:'REDUCIR'},
 {side:'SELL',usa:'AAA',fraction:1,issued_day:'2026-11-19',reason:'SALIR'},
 {side:'BUY',usa:'AAA',tranche:3,issued_day:'2026-11-19',reason:'AGREGAR TRAMO'}]};

Object.assign(fixture,{initial_capital:2000,equity:1996.06,cash:1896.06,spy_equity:2010,closed_equity:1996.06,
 positions:fixture.open_positions.map(x=>({...x,spent:102,last_mark:50,value:100,pnl_usd:-2,kind:"breakout"})),
 execution_mode:"observed",valuation_session:"2026-11-19",turnover_pct:12,costs:.5,hedge_pnl:0,core_pnl:-3.94,
 charges:{commission:.2,spread:.2,slippage:.1},pending_orders:[{side:"BUY",ticker:"CCC",kind:"rebote",reason:"Test <script>"}]});
fixture.fills[0].action="COMPRA";fixture.fills[0].reason="Versión anterior";
fixture.equity_history.forEach((x,i)=>x.spy=2000+i*10/3);
function context(src,p=fixture){
 const nodes={};const ctx={paper:p,dataset:{meta:{},statistics:[]},ruleValue:()=>30,Intl,Date,Map,Set,Number,Math,console,$:id=>nodes[id]??=( {innerHTML:'',textContent:'',className:''})};
 const helpers=src.split('\n').filter(x=>/^const (esc|usd|fmt|precise|argTime|day|signedUsd|signedPct)=/.test(x)).join('\n');
 vm.createContext(ctx);vm.runInContext(helpers+'\n'+src.slice(src.indexOf('function linePaper('),src.indexOf('// One atomic refresh')),ctx);return {ctx,nodes};
}
const {ctx,nodes}=context(source);vm.runInContext('renderPaper()',ctx);
const graph=nodes.paperGraph.innerHTML;
assert(graph.includes('Patrimonio (US$)')&&graph.includes('Rueda (fecha)'));
assert(graph.includes('US$ 2.000')&&graph.includes('US$ 1.996,06'));
assert(graph.includes('16/11')&&graph.includes('19/11'));
assert(graph.includes('stroke-dasharray')&&graph.includes('Efectivo'));
assert(graph.includes('▲ Compra')&&graph.includes('▼ Venta')&&graph.includes('■ Stop'));
assert(graph.includes('stroke="#f27b80"'));
assert(!graph.includes('NaN')&&!graph.includes('Infinity'));
for(const id of ['paperPending','paperPositions','paperClosed','paperFills']){
 assert(!/Tramos|COMPRA \d\/\d|undefined|<script>|<img/i.test(nodes[id].innerHTML),id);
}

assert(nodes.paperPending.innerHTML.includes('COMPRA · rebote'));
assert(nodes.paperPending.innerHTML.includes('&lt;script&gt;'));
assert(nodes.paperTradesSub.textContent.includes('ejecuciones'));
assert(graph.includes('SPY')&&graph.includes('#8eaaff'));
assert(nodes.paperRisk.innerHTML.includes('Cobertura')&&nodes.paperRisk.innerHTML.includes('Rotación'));
assert(nodes.paperCosts.textContent.includes('Spread'));
assert.strictEqual(nodes.paperInvested.textContent,'US$ 100');
assert(nodes.paperPositions.innerHTML.includes('Costo US$ 102'));
assert(nodes.paperClosed.innerHTML.includes('17/11 → 19/11'));
assert(nodes.paperReturn.textContent.includes('−US$ 3,94'));

ctx.dataset.statistics=[{kind:"breakout",count:29,net:12},{kind:"rebote",count:30,net:1,horizon:10}];
vm.runInContext("renderPaper()",ctx);
assert(!nodes.signalStats.innerHTML.includes('breakout')&&nodes.signalStats.innerHTML.includes('rebote'));
assert(vm.runInContext('linePaper([])',ctx).includes('próximos cierres'));
const cross=vm.runInContext("linePaper([{date:'2026-12-31',equity:1999,cash:1900},{date:'2027-01-04',equity:2001,cash:1900}],[],2000)",ctx);
assert(cross.includes('31/12/26')&&cross.includes('04/01/27'));
assert(cross.includes('stroke="#48d7bd"')&&cross.includes('stroke="#f27b80"'));
const empty=context(source,{...fixture,positions:[],pending_orders:[],closed_trades:[],fills:[]});vm.runInContext('renderPaper()',empty.ctx);assert(empty.nodes.paperPositions.innerHTML.includes('Sin posiciones'));

const live=context(source,{...fixture,provisional:true,observed_at:'2026-11-27T16:37:00Z',fills:[{...fixture.fills[0],at:'2026-11-27T16:15:00Z'}]});
vm.runInContext('renderPaper()',live.ctx);
assert(live.nodes.paperStatus.textContent.includes('provisoria'));
assert(live.nodes.paperFills.innerHTML.includes('13:15'));
assert(!/NaN|undefined|Infinity/.test(live.nodes.paperRisk.innerHTML));
console.log('Cartera, SPY, costos, cobertura, cantidades, fechas, seguridad y muestras OK');
