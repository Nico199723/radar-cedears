#!/usr/bin/env python3
"""Radar CEDEARs: señales exclusivamente sobre subyacentes USD en EE.UU.

Fuente gratuita experimental: Yahoo Finance via yfinance (uso personal, datos no garantizados).
Sin credenciales ni datos privados de cartera. Ejecutar: python scripts/actualizar.py
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import cartera
import mercado
import medicion
from chart_data import publish_charts
from earnings_calendar import earnings_for_universe, norm_symbol, fetch_nasdaq_day, fetch_yahoo
from espectro import CFG, indicators, decide, macro_policy, audit_consistency, clean_row, rsi, macd
from paper_store import load_or_initialize
from score_history import restore, update, publish

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "universo.csv"
OUT = ROOT / "docs" / "data.json"
NY_TZ = ZoneInfo("America/New_York")
AR_TZ = ZoneInfo("America/Argentina/Buenos_Aires")
SOURCE = "Yahoo Finance (yfinance), precios ajustados, USD del mercado estadounidense"

SECTORS = {
    "Aeroespacial y defensa": "ITA", "Agro": "DBA", "Bancos": "KBE",
    "Consumo básico": "XLP", "Consumo discrecional": "XLY",
    "Cripto y activos digitales": "IBIT", "Energía": "XLE",
    "Finanzas y pagos": "XLF", "Índices y ETFs": "SPY",
    "Industriales": "XLI", "Materiales y minería": "XLB",
    "Salud y biotecnología": "XLV", "Semiconductores": "SMH",
    "Software y cloud": "IGV", "Tecnología e internet": "XLK",
    "Telecomunicaciones": "IYZ", "Turismo y viajes": "JETS",
}


ETF_SYMBOLS=set(SECTORS.values()) | {
    "SPY","QQQ","TQQQ","SQQQ","SPXL","SOXL","SOXS","ARKK","IBB","XBI",
    "COPX","URA","URNM","GLD","GDX","GDXJ","SLV","USO","UNG","DBA",
    "CORN","SOYB","IBIT","ETHA","EEM","EWZ","EWJ","EFA","IWM","DIA",
    "TLT","IEF","HYG","BND","TAN","LIT","KWEB","FXI","BITO","XOP",
    "CIBR","ICLN","GSG","XME","XLC","XLU",
}


def number(v, nd=3):
    try:
        x = float(v)
        return round(x, nd) if math.isfinite(x) else None
    except (ValueError, TypeError):
        return None


def adx(df: pd.DataFrame, n=14) -> pd.Series:
    h, l, c = df["High"], df["Low"], df["Close"]
    up, down = h.diff(), -l.diff()
    pos_dm = pd.Series(np.where((up > down) & (up > 0), up, 0), index=h.index)
    neg_dm = pd.Series(np.where((down > up) & (down > 0), down, 0), index=h.index)
    tr = pd.concat([(h-l), (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    pos_di = 100 * pos_dm.ewm(alpha=1/n, adjust=False, min_periods=n).mean() / atr.replace(0,np.nan)
    neg_di = 100 * neg_dm.ewm(alpha=1/n, adjust=False, min_periods=n).mean() / atr.replace(0,np.nan)
    dx = 100 * (pos_di-neg_di).abs() / (pos_di+neg_di).replace(0,np.nan)
    return dx.ewm(alpha=1/n, adjust=False, min_periods=n).mean()


def read_catalog() -> list[dict]:
    with CATALOG.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) >= 200, "Faltan instrumentos en el catálogo"
    assert len({x['cedear'] for x in rows}) == len(rows), "CEDEAR duplicado"
    return rows


def last_complete_daily(df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Durante rueda descarta la vela diaria de hoy, que sería parcial.
    Fuera de rueda puede usar el cierre diario publicado; mostrar siempre fecha.
    """
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_convert(NY_TZ).tz_localize(None)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.dropna(subset=["Close"])
    ny = now.astimezone(NY_TZ)
    # 9:30-16:00 NY. No tratar la vela actual todavía incompleta como cierre.
    before_close = (ny.hour < 16)
    if before_close and not df.empty and df.index[-1].date() >= ny.date():
        df = df[df.index.date < ny.date()]
    return df


def technical(frame,spy,stock,schedule):
    all_rows=indicators(frame,spy.Close,stock)
    d=clean_row(all_rows.iloc[-1])
    c=frame.Close
    day=str(c.index[-1].date())
    d.update(date=day,last_at=schedule[day][1].isoformat(),adx14=number(adx(frame).iloc[-1]),
             asset_kind="ACCION" if stock else "ETF")
    for key,period in (("w","W-FRI"),("m","ME")):
        bars=c.resample(period).last().dropna()
        bars=bars[bars.index<=c.index[-1]]
        d["rsi21"+key]=number(rsi(bars,21).iloc[-1]) if len(bars)>=22 else None
        d["macd_hist_"+key]=number(macd(bars,6,13,5).iloc[-1],4) if len(bars)>=18 else None
    d.update(slope21_atr=number((d["ma21"]-all_rows.ma21.iloc[-4])/d["atr14"]) if d.get("atr14") else None,
             delta_rsi=number(all_rows.rsi14d.diff(3).iloc[-1]),delta_macd=number(all_rows.macd_hist_d.diff(3).iloc[-1]))
    return d,all_rows


def snapshots(catalog,frames,issues,local,schedule,latest,now,previous):
    etfs=ETF_SYMBOLS|set(CFG["hedges"])|{x["subyacente_usa"] for x in catalog if x["sector"]=="Índices y ETFs"}
    prev={a["ticker"]:a for a in previous.get("assets",[])}
    history,stats={},[]
    symbols={x["subyacente_usa"] for x in catalog if x["subyacente_usa"]}
    spy=frames["SPY"]
    for sym,frame in frames.items():
        if len(frame)<200: continue
        try:
            d,signal_series=technical(frame,spy,sym not in etfs,schedule)
            q=frames.get("QQQ")
            if q is not None and len(q)>20 and frame.index[-1]==q.index[-1] and frame.index[-21]==q.index[-21]:
                d["rs_qqq20"]=number(100*((frame.Close.iloc[-1]/frame.Close.iloc[-21])/(q.Close.iloc[-1]/q.Close.iloc[-21])-1))
            history[sym]=d
            if sym in symbols and sym not in issues and sym not in CFG["hedges"]:
                stats.extend(medicion.events(signal_series,frame,spy))
        except Exception:
            logging.exception("No se pudo calcular %s",sym)
            issues[sym]=["Error en los indicadores"]
    healthy=sum(s in history and s not in issues for s in symbols)
    coverage=healthy/max(1,len(symbols))
    if coverage<.60:
        raise RuntimeError(f"Cobertura USA insuficiente ({coverage:.1%}). Se conserva el corte anterior")
    assets=[dict(ticker=x["cedear"],usa=x["subyacente_usa"] or None,sector=x["sector"],
                 cedear_verificado=False,verificacion=x["observacion"],
                 earnings_is_etf=x["subyacente_usa"] in etfs) for x in catalog]
    dates,report=earnings_for_universe(assets,now.astimezone(NY_TZ).date(),
        cache_path=ROOT/".cache"/"earnings.json",
        priority={k for k,v in history.items() if (v["score"] or 0)>=CFG["entry"]},
        max_yahoo=len(catalog),yahoo_seconds=CFG["yahoo_calendar_seconds"],
        fetch_nasdaq=lambda d:mercado.retry(fetch_nasdaq_day,d,timeout=8),
        fetch_yahoo_fn=lambda sym,today:mercado.retry(fetch_yahoo,sym,today))
    def row(sym,stock,earnings,old):
        d=history.get(sym)
        warnings=issues.get(sym,[]) if d else ["Historial insuficiente" if sym else "Sin subyacente USA"]
        fresh=bool(d and not warnings and d["date"]==latest)
        if not fresh and old.get("data") and old["data"].get("date","")<=latest:
            d=dict(old["data"],score=old["score_decision"])
        decision=decide(d,earnings,stock)
        if d:
            d=d.copy()
            d.pop("score")
            if decision.get("stop_distance"):
                d.update(invalid_usd=d["price"]-decision["stop_distance"],
                         target_usd=d["price"]+decision["stop_distance"]*decision["tp_r"])
        return dict(**decision,data=d,fresh=fresh,quality=warnings,
                    last_at=d.get("last_at") if d else None)
    for a in assets:
        sym=a["usa"]
        old=prev.get(a["ticker"],{})
        e=dates.get(norm_symbol(sym)) if sym else None
        if e:
            e=dict(e,sessions=sum(latest<x<=e["date"] for x in schedule))
        a.update(row(sym,not a["earnings_is_etf"],e,old))
        liq=mercado.local_activity(local.get(a["ticker"]+".BA"),now)
        if liq is None and old.get("local"):
            liq=dict(old["local"],stale=True)
        a.update(earnings=e,local=liq,
                 liquid=bool(liq and not liq["stale"] and liq["ars"]>=CFG["min_cedear_ars"]))
    old_sectors={s["proxy"]:s for s in previous.get("sectors",[])}
    sectors=[dict(sector=name,proxy=sym,ticker=sym,**row(sym,False,None,old_sectors.get(sym,{})))
             for name,sym in SECTORS.items()]
    production_violations=audit_consistency(assets+sectors)
    if production_violations:
        raise ValueError(f"Inconsistencias de puntaje {production_violations[:8]}")
    def macro_row(sym):
        if sym in issues or sym not in history: return None
        return {k:history[sym][k] for k in ("price","date","ma50","ma200")}
    macro=macro_policy(*(macro_row(symbol) for symbol in ("SPY","QQQ","^VIX")))
    leaders=sorted((a for a in assets if a["fresh"] and a["entry"] and a["liquid"]
                    and a["usa"] not in CFG["hedges"]),key=lambda a:(-a["score_decision"],a["ticker"]))
    measured=medicion.summarize(stats)
    meta=dict(generated_at_utc=now.isoformat(timespec="seconds"),generated_at_ar=now.astimezone(AR_TZ).isoformat(),
              source=SOURCE,universe_size=len(catalog),mapped_us=len(symbols),download_coverage=round(100*coverage,1),
              rules_version=CFG["rules_version"],rules=CFG,paper_snapshot_day=latest,earnings_coverage=report,
              production_consistency_count=len(production_violations),
              sources={"USA ajustado":f"{healthy}/{len(symbols)} con cierre verificado",
                       "CEDEAR en ARS":f"{sum(bool(a['local'] and not a['local']['stale']) for a in assets)}/{len(assets)} con volumen",
                       "Nasdaq":f"{report['nasdaq_days_ok']}/{report['nasdaq_days_requested']} fechas",
                       "Yahoo balances":f"{report['from_yahoo']} fechas · errores {report['yahoo_errors']}",
                       "Balances":f"{report['with_date']}/{report['stocks']} acciones · {report['from_cache']} en caché"})
    return dict(meta=meta,macro=macro,assets=assets,sectors=sectors,statistics=measured,
                rebounds=[a["ticker"] for a in assets if a["fresh"] and a["data"]["rebound"]],
                top5=[a["ticker"] for a in leaders[:5]])


def write_json(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":"),allow_nan=False),encoding="utf-8")
    tmp.replace(path)


def generate(catalog,preview=False):
    now=datetime.now(timezone.utc)
    schedule=mercado.sessions(now)
    symbols={x["subyacente_usa"] for x in catalog if x["subyacente_usa"]}
    symbols|=set(SECTORS.values())|{"SPY","QQQ","^VIX"}
    raw=mercado.download(symbols)
    frames,issues,latest=mercado.daily(raw,schedule,now)
    if "SPY" not in frames or "SPY" in issues or len(frames["SPY"])<250:
        raise RuntimeError("SPY incompleto. Se conserva la publicación anterior")
    local=mercado.download([a["cedear"]+".BA" for a in catalog],"ba")
    previous={}
    if OUT.is_file():
        try:
            cached=json.loads(OUT.read_text(encoding="utf-8"))
            if cached.get("meta",{}).get("rules_version")==CFG["rules_version"]:
                previous=cached
        except (ValueError,OSError):
            logging.warning("Caché previa de mercado ilegible")
    result=snapshots(catalog,frames,issues,local,schedule,latest,now,previous)
    if preview:
        from paper_sim import new_ledger
        state=new_ledger(latest,now.isoformat())
    else:
        state=load_or_initialize(latest,now.isoformat())
    at=datetime.now(timezone.utc)
    today=at.astimezone(NY_TZ).date().isoformat()
    live_day=None
    quotes={}
    valid={s:f for s,f in frames.items() if s not in issues}
    if issues:
        logging.warning("Símbolos con alertas de calidad %s",issues)
    if today in schedule and schedule[today][0]<=at<schedule[today][1]:
        live_day=today
        wanted=set(state["positions"])|{x["usa"] for x in state["orders"]}|{"SPY","QQQ"}
        wanted|={a["usa"] for a in result["assets"] if a["fresh"] and a["liquid"]}
        intraday=mercado.download(wanted,"live")
        at=datetime.now(timezone.utc)
        if at>=schedule[today][1]:
            raise RuntimeError("La corrida cruzó el cierre. Esperar el siguiente corte completo")
        for sym,f in intraday.items():
            q=mercado.quote(f,at,schedule[today][0],today)
            if q and sym in valid:
                change=abs(q["price"]/float(valid[sym].Close.iloc[-1])-1)
                if change<=CFG["max_unexplained_jump"]:
                    quotes[sym]=q
        for a in result["assets"]:
            if a["usa"] in quotes:
                a["quote"]=quotes[a["usa"]]
        result["meta"]["sources"]["Intradía provisorio"]=f"{len(quotes)}/{len(wanted)} cotizaciones"
    else:
        result["meta"]["sources"]["Intradía"]="Fuera de rueda"
    if not preview and previous.get("meta",{}).get("paper_snapshot_day","")>state["last_session"]:
        raise RuntimeError("El libro no alcanza el último corte válido. Revisar los artefactos")
    state=cartera.process(state,valid,result["assets"],result["macro"]["factor"],list(schedule),
                           at.isoformat(),live_day,quotes)
    paper_public=cartera.summary(state,frames,live_day)
    result["meta"]["snapshot_id"]=at.isoformat()
    paper_public["snapshot_id"]=result["meta"]["snapshot_id"]
    write_json(ROOT/".paper"/"ledger.json",state)
    write_json(ROOT/"docs"/"paper.json",paper_public)
    result["meta"]["charts"]=publish_charts(valid,now,ROOT/"docs"/"charts")
    scores={"schema":1,"series":{}} if preview else restore()
    publish(update(scores,result),result,ROOT)
    result['meta']['completed_at_utc']=datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(OUT,result)
    logging.info("Cierre %s · %s · %d líquidos · %d candidatos · %d celdas medibles",latest,
        result["meta"]["sources"],sum(a["liquid"] for a in result["assets"]),len(state["orders"]),len(result["statistics"]))


def main():
    logging.basicConfig(level=logging.INFO,format="%(levelname)s %(message)s")
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--preview",action="store_true",help="Prueba en checkout efímero, sin recuperar ni publicar la cartera")
    args=parser.parse_args()
    catalog=read_catalog()
    if args.check:
        logging.info("Configuración válida · %s · %d CEDEARs",CFG["rules_version"],len(catalog))
        return
    generate(catalog,args.preview)


if __name__=="__main__":
    main()
