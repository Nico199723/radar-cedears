"""Estudio de eventos, separado de la contabilidad real de la simulación."""
from collections import defaultdict

import numpy as np
import pandas as pd

from espectro import CFG, TYPES, costs


def events(features, prices, spy, cfg=CFG):
    """Entrada en apertura siguiente, horizonte N hasta cierre t+N. Sin rellenar huecos."""
    fee, impact = costs(cfg)
    prices=prices.reindex(spy.index)
    f=features.reindex(spy.index)
    dist=f.atr14.where(f.weak.ne(True), f.atr14*cfg["rebound"]["weak_stop_atr"]/cfg["stop_atr"])*cfg["stop_atr"]
    entry=prices.Open.shift(-1)*(1+impact)*(1+fee)
    benchmark=spy.Open.shift(-1)
    good=(prices.Close.notna() & spy.Close.notna() & prices.Open.notna() & spy.Open.notna())
    valid=f.onset.eq(True) & (entry>0) & (benchmark>0) & (dist>0)
    first=spy.index[-min(len(spy),cfg["oos_sessions"])]
    for n in (5,10,20):
        end=prices.Close.shift(-n)*(1-impact)*(1-fee)
        complete=good.rolling(n+1).sum().shift(-n).eq(n+1)
        rows=pd.DataFrame({"tipo":f.kind, "neto":100*(end/entry-1),
                           "spy":100*(spy.Close.shift(-n)/benchmark-1),
                           "r":(end-entry)/dist})
        for row in rows[valid & complete & (rows.index>=first)].dropna().itertuples():
            yield row.tipo,n,row.neto,row.spy,row.r


def summarize(observations,cfg=CFG):
    group=defaultdict(list)
    for kind,n,*x in observations:
        if np.isfinite(x).all():
            group[kind,n].append(x)
    result=[]
    for kind in TYPES:
        for n in (5,10,20):
            rows=group[kind,n]
            if len(rows)<cfg["min_cases"]:
                continue
            ret,spy,r=np.mean(rows, axis=0)
            result.append(dict(kind=kind,horizon=n,count=len(rows),net=round(float(ret),3),
                               spy=round(float(spy),3),excess=round(float(ret-spy),3),r=round(float(r),3)))
    return result
