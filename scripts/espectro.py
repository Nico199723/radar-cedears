"""Única regla activa. Cada fila depende sólo de velas cerradas hasta esa fecha."""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd


def settings(path=Path(__file__).resolve().parents[1]/"config/radar.json"):
    cfg = json.loads(path.read_text(encoding="utf8"))
    if not 0 <= cfg["exit"] < cfg["entry"] <= 100 or sum(cfg["family_caps"].values()) != 100:
        raise ValueError("Bandas o aportes incorrectos")
    if cfg["execution"] not in ("open", "observed") or cfg["min_cases"] < 30:
        raise ValueError("Ejecución o tamaño muestral incorrectos")
    if not (0 < cfg["risk_trade"] <= cfg["max_weight"] <= cfg["max_group"] <= 1):
        raise ValueError("Límites de exposición incorrectos")
    if min(cfg["cost_bps"].values()) < 0 or cfg["stop_atr"] <= 0 or cfg["max_positions"] < 1:
        raise ValueError("Costos o límites inválidos")
    return cfg


CFG = settings()
TYPES = ("breakout", "retroceso", "rebote")
FAMILIES = tuple(CFG["family_caps"])


def wilder(s, n=14):
    valid = s.dropna()
    if len(valid) < n:
        return pd.Series(np.nan, index=s.index)
    seed = valid.iloc[n-1:].copy()
    seed.iloc[0] = valid.iloc[:n].mean()
    return seed.ewm(alpha=1/n, adjust=False).mean().reindex(s.index)


def rsi(c, n=14):
    diff = c.diff()
    gain, loss = wilder(diff.clip(lower=0), n), wilder((-diff).clip(lower=0), n)
    return (100*gain/(gain+loss)).mask(gain+loss == 0, 50)


def macd(c, a=12, b=26, n=9):
    line = c.ewm(span=a, adjust=False).mean() - c.ewm(span=b, adjust=False).mean()
    return line - line.ewm(span=n, adjust=False).mean()


def age(event):
    idx = pd.Series(np.arange(len(event)), index=event.index)
    return idx - idx.where(event).ffill()


def unit(s):
    return s.clip(0, 1)


def indicators(frame, spy, stock=True, cfg=CFG):
    """Una sola pasada para última observación, estudio de señales y comparativa."""
    c,h,l,v = (frame[k].astype(float) for k in ("Close","High","Low","Volume"))
    prev = c.shift()
    atr = wilder(pd.concat([h-l, (h-prev).abs(), (l-prev).abs()], axis=1).max(axis=1))
    atr = atr.where(atr > 0)
    out = pd.DataFrame({"price":c, "atr14":atr}, index=c.index)
    for n in (20,21,50,200):
        ma = c.rolling(n).mean()
        out[f"ma{n}"] = ma
        out[f"dist{n}_atr"] = (c-ma)/atr
    d, d50, d200 = out.dist21_atr, out.dist50_atr, out.dist200_atr
    up, down = (d>=0)&(d.shift()<0), (d<0)&(d.shift()>=0)
    out["cross_up21"] = up
    out["since_up"], out["since_down"] = age(up), age(down)
    out["sma21_age"] = age(up|down)
    out["sma21_state"] = np.where(d>=0, "SOBRE SMA21", "BAJO SMA21")
    touch = ((l-out.ma200).abs() <= .65*atr) & (c >= out.ma200)
    floor = (age(touch)<=4) & (c>prev) & (d200>=0) & (d200<2.5)
    out["floor200"], out["since_floor"] = floor, age(touch)
    out["roc20"] = 100*c.pct_change(20,fill_method=None)
    out["advance_atr"] = (c-c.shift(5))/atr
    out["high20"],out["low20"] = h.shift().rolling(20).max(), l.rolling(20).min()
    rv = v/v.shift().rolling(20).mean().replace(0,np.nan)
    obv = (np.sign(c.diff())*v).rolling(10).sum()
    out["rvol20"],out["obv_up10"] = rv, obv>0
    out["dollar_volume20"] = (c*v).rolling(20).mean()
    r, m = rsi(c), macd(c)
    stoch = 100*(c-l.rolling(14).min())/(h.rolling(14).max()-l.rolling(14).min()).replace(0,np.nan)
    out["rsi14d"],out["macd_hist_d"],out["stoch"] = r,m,stoch
    out["vol20"] = c.pct_change(fill_method=None).rolling(20).std()*100*np.sqrt(252)
    returns = c.pct_change(fill_method=None)
    market = spy.pct_change(fill_method=None).reindex(c.index)
    out["beta"] = returns.rolling(63).cov(market)/market.rolling(63).var().replace(0,np.nan)
    out["rs_spy20"] = 100*((c/c.shift(20))/(spy/spy.shift(20)).reindex(c.index)-1)
    rb = cfg["rebound"]
    washed = (r<=rb["rsi"]) & (d<=-rb["below_atr"])
    turn = (c>h.shift()) | ((r>r.shift()) & (r.shift()<=r.shift(2)))
    rebound = (washed|washed.shift(1,fill_value=False)) & turn & stock
    out["rebound"], out["weak"] = rebound, rebound & (d200<0)
    out["prior_rsi"],out["prior_dist"] = r.shift(),d.shift()
    out["trigger"] = np.where(c>h.shift(),"Cierre sobre máximo previo",
                              np.where(turn, "RSI giró al alza", ""))
    breakout = c>out.high20
    out["breakout"] = breakout
    out["kind"] = np.select([rebound,breakout],["rebote","breakout"],default="retroceso")
    out["extended"] = d>cfg["extended_atr"]
    out["retest"] = out.extended.shift(1,fill_value=False) & ~out.extended
    # La extensión positiva satura el aporte. Nunca se descuenta por perseguir precio.
    fresh_cross = (1-out.sma21_age/10).clip(0,1).fillna(0)
    trend = (.27*unit(.5+d200/5)+.19*unit(.5+d50/4)+.22*unit(.5+d/2)
             +.15*unit(.5+out.ma21.diff(5)/atr)+.09*unit(.5+out.ma50.diff(10)/atr)
             +.08*(.5+.5*np.sign(d)*fresh_cross)+.12*floor)
    mom = (.30*unit((r-34)/30)+.25*unit(.5+m/atr*2)+.15*unit(stoch.fillna(50)/90)
           +.16*unit(.5+out.advance_atr/5)+.14*unit(.5+(r-r.shift(3))/20))
    volume = (.60*unit(.5+(rv.fillna(1)-1)*np.sign(c-prev)*.65)
              +.40*unit(.5+obv/v.rolling(10).sum().replace(0,np.nan)*.85).fillna(.5))
    vol = unit(1-atr/c*8)
    # El giro confirmado recupera parte del aporte dentro de las mismas familias.
    parts = {"tendencia":trend.where(~rebound, .54+.13*(d200>=0)+.08*floor),
             "momentum":mom.where(~rebound, .76+.14*(c>h.shift())+.10*unit(r.diff()/7)),
             "volumen":volume, "volatilidad":vol}
    for fam, values in parts.items():
        out[fam] = (unit(values)*cfg["family_caps"][fam]).round(2)
    ok = out.ma200.notna() & atr.notna() & (c>0)
    out["score"] = out[list(FAMILIES)].sum(axis=1,min_count=len(FAMILIES)).round(1).where(ok)
    out["entry"] = (out.score >= cfg["entry"]) & ~out.extended
    out["exit"] = out.score < cfg["exit"]
    # En la zona intermedia se conserva el estado de la última transición.
    out["active"] = out.entry.astype(float).where(out.entry|out.exit).ffill().fillna(0).astype(bool)
    out["onset"] = out.entry & ~out.active.shift(1,fill_value=False)
    out["trend"] = np.select([(d50>0)&(out.ma50>out.ma200)&(out.ma50.diff(5)>0),
                              (d50<0)&(out.ma50<out.ma200)&(out.ma50.diff(5)<0)],
                             ["ALCISTA","BAJISTA"], default="EN TRANSICIÓN")
    return out


def clean_row(series):
    result = {}
    for key,value in series.items():
        if isinstance(value, np.generic):
            value = value.item()
        if isinstance(value, float):
            value = round(value,6) if math.isfinite(value) else None
        result[key] = value
    return result


def macro_policy(spy, qqq, vix, cfg=CFG):
    params=cfg["macro"]
    unknown=not all(x and x.get("ma50") and x.get("price") for x in (spy,qqq,vix))
    negatives=0 if unknown else int(spy["price"]<spy["ma50"])+int(qqq["price"]<qqq["ma50"])+int(
        vix["price"]>vix["ma50"] or vix["price"]>=params["vix_high"])
    key=("caution" if unknown else "stress" if negatives>=2 or vix["price"]>=params["vix_stress"]
         else "caution" if negatives else "normal")
    label={"normal":"FAVORABLE","caution":"MIXTO","stress":"DEFENSIVO"}[key]
    return {"state":"NO VERIFICADO" if unknown else label, "factor":params[key],
            "spy":spy,"qqq":qqq,"vix":(vix or {}).get("price"), "vix_ma50":(vix or {}).get("ma50"),
            "reason":"Presupuesto de riesgo de la cartera. SPY y QQQ bajo SMA50 o VIX sobre SMA50 suman presión."}


def decide(d, earnings=None, stock=True, cfg=CFG):
    if not d or d.get("score") is None:
        return dict(signal="SIN DATOS",tone="neutral",score_decision=None,entry=False,
                    reasons=["Histórico insuficiente para las medias o el ATR."])
    score=d["score"]
    weak=d["weak"]
    factor=cfg["rebound"]["weak_size" if weak else "size"] if d["rebound"] else 1.
    warnings=[]
    if d["extended"] or d["retest"]:
        factor*=cfg["extended_size"]
        warnings.append("Extendida · esperar retroceso" if d["extended"] else "Primer retroceso tras extensión")
    if stock and (not earnings or earnings.get("sessions") is None):
        factor*=cfg["unknown_earnings_size"]
        warnings.append("Balance sin dato")
    elif stock and earnings["sessions"]<cfg["earnings_sessions"]:
        factor*=cfg["earnings_size"]
        warnings.append(f"Balance en {earnings['sessions']} ruedas")
    if d["rebound"]:
        warnings.append("Rebote bajo SMA200 · stop corto y salida temporal" if weak else "Giro sobre SMA200")
    if score>=cfg["entry"] and d["extended"]:
        sig,tone="ESPERAR RETROCESO","watch"
    elif d["entry"]:
        sig,tone=("COMPRA CON PRECAUCIÓN","caution") if factor<1 else ("COMPRA CONDICIONAL","up")
    elif d["exit"]:
        sig,tone="SALIR / EVITAR","down"
    else:
        sig,tone=("MANTENER","hold") if d["active"] else ("ESPERAR","hold")
    beta = d.get("beta")
    tp=cfg["take_profit_r"]*max(.75,min(1.5,abs(beta) if beta is not None else 1))
    dist=d["atr14"]*(cfg["rebound"]["weak_stop_atr"] if weak else cfg["stop_atr"])
    reasons=[f"{d['trend']} · {score}/100", f"SMA21 {d['dist21_atr']:+.2f} ATR · avance 5 ruedas {d['advance_atr']:+.2f} ATR"]
    if d["floor200"]:
        reasons.append("Piso reciente y rebote en SMA200")
    if d["trigger"] and d["rebound"]:
        reasons.append(d["trigger"])
    return dict(signal=sig,tone=tone,score_decision=score,entry=bool(d["entry"]),kind=d["kind"],
                size_factor=round(factor,4),stop_distance=round(dist,6),tp_r=round(tp,4),
                max_hold=cfg["rebound"]["weak_max_sessions"] if weak else None,
                reasons=reasons+warnings, warnings=warnings)


def costs(cfg=CFG):
    bps=cfg["cost_bps"]
    return bps["commission"]/10000,(bps["slippage"]+bps["spread_full"]/2)/10000


def audit_consistency(rows,cfg=CFG):
    errors=[]
    for a in rows:
        s=a.get("score_decision")
        if s is None:
            if a.get("entry"): errors.append(a["ticker"])
            continue
        d=a["data"]
        if not 0<=s<=100 or bool(a["entry"]) != (s>=cfg["entry"] and not d["extended"]) or (
                abs(sum(d[f] for f in FAMILIES)-s)>.051):
            errors.append(a["ticker"])
    return errors
