"""Prueba prospectiva simulada, parámetros fijos. Misma ejecución y costos en ambas ramas."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from actualizar import last_complete_daily
from mercado import download
from backtest import close_time, macro_history, normalize
from decision_engine import decide as former, BUY_SIGNALS
from legacy_v2 import compute as baseline
from espectro import CFG, costs, indicators
from medicion import events, summarize

UNIVERSE="AAPL MSFT NVDA AMD AVGO GOOGL AMZN META ORCL PLTR JPM V KO WMT UNH XOM CVX TSLA MELI PBR".split()


def run():
    now=datetime.now(timezone.utc)
    frames=download(UNIVERSE+["SPY","QQQ","^VIX"])
    frames={s:normalize(last_complete_daily(f,now)) for s,f in frames.items()}
    spy,q,v=(frames[s] for s in ("SPY","QQQ","^VIX"))
    macro=macro_history(spy,q,v)
    ix=spy.index[-CFG["oos_sessions"]:]
    observations=[]
    omitted=[]
    results={"v2":[],"v3":[]}
    for sym in UNIVERSE:
        data=frames.get(sym)
        if data is None or not ix.isin(data.index).all() or len(data)<len(ix)+245:
            omitted.append(sym)
            continue
        f=indicators(data,spy.Close)
        observations.extend(events(f,data,spy))
        old,new=[],[]
        for day in ix:
            d=baseline(data.loc[:day],close_time(day),True,spy.Close.loc[:day],q.Close.loc[:day])
            prior=former(d,macro.get(day,"NO VERIFICADO"),v.Close.get(day),True)
            old.append((prior.signal in BUY_SIGNALS,prior.signal.startswith(("SALIR","REDUCIR"))))
            new.append((bool(f.entry[day]),bool(f.exit[day])))
        for version,side in (("v2",old),("v3",new)):
            results[version].append(simulate(data.loc[ix],f.loc[ix],side))
        print(sym,flush=True)
    if len(results["v3"])<12:
        raise ValueError("Muestra insuficiente")
    summary={"inicio":str(ix[0].date()),"fin":str(ix[-1].date()),"activos":len(results["v3"]),"omitidos":omitted,
             "señales":summarize(observations)}
    for v, record in results.items():
        equity=np.mean([r[0] for r in record],axis=0)
        outcomes=[o for _,episodes in record for o in episodes]
        streak=worst=0
        for _,r in sorted(outcomes,key=lambda o:o[0]):
            streak=streak+1 if r<0 else 0
            worst=max(streak,worst)
        stats={"n":len(outcomes)}
        if len(outcomes)>=CFG["min_cases"]:
            rr=[o[1] for o in outcomes]
            stats.update(acierto=round(float(np.mean(np.array(rr)>0)*100),2),
                         media_R=round(float(np.mean(rr)),3), racha=worst,
                         mdd=round(float((equity/np.maximum.accumulate(equity)-1).min()*100),2),
                         retorno=round(float(100*(equity[-1]-1)),2))
        summary[v]=stats
    print("COMPARATIVA",json.dumps(summary,ensure_ascii=False))
    Path("comparacion-v3.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False))


def simulate(df,f,side):
    # Una subcuenta de igual peso por ticker, una posición por vez, sin apalancar.
    cash=1.
    equity=[cash]
    outcomes=[]
    shares=0
    cooldown=0
    fee,impact=costs()
    for i, (day,bar) in enumerate(df.iterrows()):
        if not i: continue
        on,off=side[i-1]
        if not shares and on and i>cooldown:
            price=bar.Open*(1+impact)
            distance=f.atr14.iloc[i-1]*CFG["stop_atr"]
            if not 0<distance<price:
                equity.append(cash)
                continue
            shares=cash/(price*(1+fee))
            stop=price-distance
            beta=f.beta.iloc[i-1]
            limit=price+distance*CFG["take_profit_r"]*np.clip(abs(beta) if np.isfinite(beta) else 1,.75,1.5)
        if shares:
            sale=None
            if off or bar.Open<=stop or bar.Open>=limit: sale=bar.Open
            elif bar.Low<=stop: sale=stop
            elif bar.High>=limit: sale=limit
            elif i==len(df)-1: sale=bar.Close
            if sale is not None:
                net=shares*sale*(1-impact)*(1-fee)
                outcomes.append((day,(net-cash)/(shares*distance)))
                if sale<=stop: cooldown=i+CFG["cooldown"]
                cash=net
                shares=0
        equity.append(shares*bar.Close if shares else cash)
    return equity, outcomes


if __name__=="__main__":
    run()
