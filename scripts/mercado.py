"""Fuentes de mercado. Los relojes de cierre, de consulta y de cotización son distintos."""
from datetime import datetime, timedelta, timezone
import logging
import math
import time
from zoneinfo import ZoneInfo

import pandas as pd
import numpy as np

from espectro import CFG

NY=ZoneInfo("America/New_York")
BA=ZoneInfo("America/Argentina/Buenos_Aires")


def sessions(now):
    import exchange_calendars as xcals
    today=now.astimezone(NY).date()
    cal=xcals.get_calendar("XNYS",start=str(today-timedelta(days=1200)),end=str(today+timedelta(days=550)))
    return {str(i.date()):(a.to_pydatetime(),b.to_pydatetime())
            for i,a,b in cal.schedule[["open","close"]].itertuples()}


def retry(func, *args, sleep=time.sleep, **kwargs):
    for attempt in range(2):
        try:
            return func(*args,**kwargs)
        except Exception:
            if attempt: raise
            sleep(1)


def download(symbols,mode="us",fetch=None,sleep=time.sleep):
    if fetch is None:
        import yfinance as yf
        fetch=yf.download
    out={}
    live=mode=="live"
    required={"Close"} if live else ({"Close","Volume"} if mode=="ba" else {"Open","High","Low","Close","Volume"})
    todo=sorted(set(symbols))
    for attempt in range(2):
        if attempt: sleep(3)
        for i in range(0,len(todo),30):
            batch=todo[i:i+30]
            try:
                df=fetch(batch,period={"us":"3y","ba":"3mo","live":"5d"}[mode],interval="5m" if live else "1d",
                         auto_adjust=mode!="ba",actions=mode=="us",group_by="ticker",threads=6,progress=False,
                         timeout=12,prepost=False,ignore_tz=not live)
                for symbol in batch:
                    if df is None or df.empty: continue
                    if isinstance(df.columns,pd.MultiIndex):
                        if symbol not in df.columns.get_level_values(0): continue
                        f=df[symbol].copy()
                    elif len(batch)==1: f=df.copy()
                    else: continue
                    if not required.issubset(f.columns): continue
                    f=f.dropna(subset=["Close"]).sort_index()
                    if not f.empty: out[symbol]=f[~f.index.duplicated(keep="last")]
            except Exception as exc:
                logging.warning("Descarga %s lote %d intento %d (%s)",mode,i,attempt+1,type(exc).__name__)
            sleep(.35)
        todo=[s for s in todo if s not in out]
        if not todo: break
    logging.info("%s: %d series, %d faltantes",mode,len(out),len(todo))
    return out


def daily(raw,schedule,now):
    closed=[day for day,(_,end) in schedule.items() if end<=now]
    index=pd.to_datetime(closed)
    frames,issues={},{}
    for sym,f in raw.items():
        f=f.copy()
        f.index=pd.to_datetime(f.index).tz_localize(None).normalize()
        f=f.loc[f.index.isin(index)].sort_index()
        if f.empty: continue
        quality=[]
        latest=str(f.index[-1].date())
        if latest!=closed[-1]: quality.append("Cierre atrasado")
        bars=f[["Open","Low","High","Close"]]
        invalid=(~np.isfinite(bars).all(axis=1) | (bars<=0).any(axis=1)
                 | (f.High+1e-5<bars.max(axis=1)) | (f.Low-1e-5>bars.min(axis=1)))
        if invalid.tail(21).any(): quality.append("OHLC inválido")
        f=f.loc[~invalid]
        if f.empty: continue
        gaps=index[-21:].difference(f.index)
        if len(gaps): quality.append(f"Faltan {len(gaps)} velas de 21")
        split=f.get("Stock Splits",pd.Series(0,index=f.index)).fillna(0)>0
        jumped=(f.Close.pct_change(fill_method=None).abs()>CFG["max_unexplained_jump"]) & ~split
        if jumped.tail(2).any(): quality.append("Salto sin split informado")
        if sym!="^VIX" and not (f.Volume.iloc[-1]>0): quality.append("Volumen sin verificar")
        if quality: issues[sym]=quality
        frames[sym]=f
    return frames,issues,closed[-1]


def local_activity(f,now,cfg=CFG):
    if f is None or f.empty: return None
    clock=now.astimezone(BA)
    # Un cierre local del día se admite sólo después de las 18 h de Argentina.
    cutoff=clock.date() if clock.hour>=18 else clock.date()-timedelta(days=1)
    window=cfg["liquidity_sessions"]
    f=f.loc[f.index.date<=cutoff].tail(window)
    if len(f)<window or f[["Volume","Close"]].isna().any().any(): return None
    value=float((f.Close*f.Volume).mean())
    if not math.isfinite(value) or value<0: return None
    return {"ars":round(value,2),"date":str(f.index[-1].date()),
            "stale":(clock.date()-f.index[-1].date()).days>cfg["local_max_age_days"]}


def quote(f,now,start,day,cfg=CFG):
    if f is None or f.empty or f.index.tz is None: return None
    # El timestamp Yahoo es el comienzo de la vela. Sólo barras de cinco minutos terminadas.
    end=f.index+pd.Timedelta(minutes=5)
    f=f.loc[(f.index>=start)&(end<=now)]
    if f.empty: return None
    at=(f.index[-1]+pd.Timedelta(minutes=5)).to_pydatetime().astimezone(timezone.utc)
    price=float(f.Close.iloc[-1])
    if not math.isfinite(price) or price<=0 or (now-at).total_seconds()>60*cfg["intraday_max_minutes"]: return None
    return {"at":at.isoformat(),"date":day,"price":price,"provisional":True}
