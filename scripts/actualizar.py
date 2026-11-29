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
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from radar_features import volume_profile, ranking_score, cautious_signal, top_five, sma21_priority, ranking_stock_21, relative_strength, risk_policy, buy_candidate, legacy_entry_rank
from earnings_calendar import earnings_for_universe, balance_label, norm_symbol
from paper_sim import process_ledger, public_summary, session_frame, VERSION as PAPER_VERSION
from paper_store import load_or_initialize

# Se activa sólo tras contrastar baseline y candidato en datos fuera de muestra.
ENABLE_CAUTION_ENTRIES = True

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
}


def presentation_rules():
    """Expose existing constants for UI text only; never feed trading decisions."""
    from radar_features import MIN_OPTION_SCORE
    from decision_engine import BUY_FLOOR, PRIORITY_FLOOR
    return {
        'thresholds': {'watch': MIN_OPTION_SCORE, 'buy': BUY_FLOOR, 'priority': PRIORITY_FLOOR},
        'policy_normal': risk_policy('FAVORABLE', 0.0),
        'policy_prudent': risk_policy('DEFENSIVO', 0.0),
    }


def number(v, nd=3):
    try:
        x = float(v)
        return round(x, nd) if math.isfinite(x) else None
    except (ValueError, TypeError):
        return None


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    diff = close.diff()
    up = diff.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    down = (-diff.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / down.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(down.ne(0), 100).where((down.ne(0) | up.ne(0)), 50)


def macd_hist(close: pd.Series, short=12, long=26, signal=9) -> pd.Series:
    macd = close.ewm(span=short, adjust=False).mean() - close.ewm(span=long, adjust=False).mean()
    return macd - macd.ewm(span=signal, adjust=False).mean()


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


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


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


def compute(df: pd.DataFrame, now: datetime, is_stock: bool = False,
            spy_close: pd.Series | None = None,
            qqq_close: pd.Series | None = None) -> dict | None:
    df = last_complete_daily(df, now)
    if len(df) < 240:
        return None
    c = df["Close"].astype(float)
    if not math.isfinite(float(c.iloc[-1])) or float(c.iloc[-1]) <= 0:
        return None
    date = df.index[-1].date()
    price = float(c.iloc[-1])
    ma20 = float(c.tail(20).mean())
    ma50 = float(c.tail(50).mean())
    ma200 = float(c.tail(200).mean())
    rsi_daily = rsi(c,14)
    macd_daily = macd_hist(c)
    rsiD = float(rsi_daily.iloc[-1])
    histD = float(macd_daily.iloc[-1])
    roc20 = float((price / c.iloc[-21] - 1) * 100)
    vol = float(c.pct_change().tail(20).std() * np.sqrt(252) * 100)
    # Semana completa: sólo viernes cerrado, evita RSI semanal parcial.
    weekly = c.resample("W-FRI").last().dropna()
    weekly = weekly[weekly.index.date <= date]
    rsiW = number(rsi(weekly, 21).iloc[-1], 2) if len(weekly) > 24 else None
    histW = number(macd_hist(weekly, 6, 13, 5).iloc[-1], 4) if len(weekly) > 24 else None
    # Mensual: usar último mes totalmente finalizado.
    monthly = c.resample("ME").last().dropna()
    monthly = monthly[monthly.index.to_period("M") < pd.Period(date, freq="M")]
    rsiM = number(rsi(monthly, 21).iloc[-1], 2) if len(monthly)>24 else None
    histM = number(macd_hist(monthly, 6, 13, 5).iloc[-1], 4) if len(monthly)>24 else None
    adxD = number(adx(df).iloc[-1],2) if {"High", "Low", "Close"} <= set(df.columns) else None
    # Score replica conceptualmente los pesos documentados en Sheets (0-100).
    macd_pct = histD / price * 100
    histW_pct = ((histW or 0) / price) * 100
    score = (
        clamp(10 + 10 * (price / ma200 - 1) / .12, 0, 20)
        + clamp(7.5 + 7.5 * (price / ma50 - 1) / .08, 0, 15)
        + clamp(15 - abs(rsiD - 56) * .55, 0, 15)
        + clamp(7.5 + macd_pct * 18, 0, 15)
        + clamp(7.5 + roc20 * .55, 0, 15)
        + clamp(10 - vol * 10 / 90, 0, 10)
        + clamp(5 - abs((rsiW if rsiW is not None else 50) - 55) * .16, 0, 5)
        + clamp(2.5 + histW_pct * 15, 0, 5)
    )
    slope50 = float(c.tail(50).mean() - c.iloc[-55:-5].mean())
    if price > ma50 > ma200 and slope50 > 0:
        trend = "ALCISTA"
    elif price < ma50 < ma200 and slope50 < 0:
        trend = "BAJISTA"
    elif price > ma200 and price < ma50 or (price < ma200 and price > ma50):
        trend = "EN TRANSICIÓN"
    else:
        trend = "LATERAL"
    high20 = number(df["High"].iloc[-21:-1].max()) if "High" in df else None
    low20 = number(df["Low"].tail(20).min()) if "Low" in df else None
    avg_volume20 = number(df["Volume"].tail(20).mean(), 0) if "Volume" in df else None
    curr_volume = number(df["Volume"].iloc[-1], 0) if "Volume" in df else None
    prev = float(c.iloc[-2])
    near20 = -.01 <= price / ma20 - 1 <= .03 and price > prev
    breakout = high20 is not None and price > high20 and curr_volume is not None and avg_volume20 and curr_volume >= avg_volume20 * 1.1
    # No es stop de opción ni nivel ejecutivo: invalidación de referencia swing.
    invalid = number(min(ma50, low20) if low20 and trend != 'BAJISTA' else ma50, 2)
    risk = (price - invalid) if invalid is not None else None
    if risk and risk > 0 and price / invalid < 1.6:
        obj1 = round(price + 2 * risk, 2)
        obj2 = round(price + 3 * risk, 2)
    else:
        obj1 = obj2 = None
    volumes = volume_profile(df) if {"Volume", "High", "Low"} <= set(df.columns) else {}
    sma21 = sma21_priority(c,rsi_daily,macd_daily,volumes.get('atr14'))
    rs = relative_strength(c,spy_close,qqq_close)
    result = {
        "date":date.isoformat(), "price":number(price,3), "ma20":number(ma20,3),
        "ma50":number(ma50,3), "ma200":number(ma200,3),
        "rsi14d":number(rsiD,2), "rsi21w":rsiW, "rsi21m":rsiM,
        "macd_hist_d":number(histD,4), "macd_hist_w":histW, "macd_hist_m":histM,
        "roc20":number(roc20,2),"vol20":number(vol,2),"adx14":adxD,
        "score":int(round(score)),"trend":trend,
        "high20":high20,"low20":low20,"near20":near20,"breakout":bool(breakout),
        "invalid_usd":invalid,"target_2r":obj1,"target_3r":obj2,
    }
    result.update(volumes)
    result.update(sma21)
    result.update(rs)
    # La estrategia de compras se conserva durante la prueba forward/OOS:
    # mostrar Score Oportunidad nuevo sin alterar ocultamente el umbral actual.
    old_rank,old_penalty=legacy_entry_rank(c,rsi_daily,macd_daily,result,is_stock)
    result["rank_score_signal"]=old_rank
    result["rank_penalty_signal"]=old_penalty
    result["rank_score"] = ranking_stock_21(result) if is_stock else ranking_score(result)
    result["asset_kind"] = "ACCION" if is_stock else "ETF / INDICE / NO CLASIFICADO"
    return result


def get_signal(row: dict | None, macro: str, fresh: bool) -> tuple[str,str,list[str]]:
    if row is None:
        return "SIN DATOS", "neutral", ["Cotización del subyacente USD no disponible o histórico insuficiente"]
    if not fresh:
        return "DATOS VIEJOS", "neutral", ["Último cierre demasiado antiguo; no tomar señal"]
    p, m20, m50, m200 = row["price"],row["ma20"],row["ma50"],row["ma200"]
    sc,rsiD,macdD=row["score"],row["rsi14d"],row["macd_hist_d"]
    reasons = [f"Tendencia {row['trend'].lower()}; score técnico {sc}/100", f"RSI14 diario {rsiD:.1f}, MACD diario {'positivo' if macdD>0 else 'negativo'}"]
    if row.get("cross_up21"):
        reasons.append("Cruce alcista confirmado del cierre diario sobre SMA21: priorizar vigilancia, no implica compra aislada")
    elif row.get("cross_down21"):
        reasons.append("Cruce bajista del cierre diario bajo SMA21: revisar estructura y proteger riesgo")
    bearish = p < m200 and macdD < 0 and rsiD < 40
    reduced = ((p < m50 and macdD < 0 and rsiD < 48) or sc < 30)
    bull = sc >= 73 and p > m50 > m200 and 46 <= rsiD <= 70 and macdD > 0
    entry = bool(row["near20"] or row["breakout"])
    if bearish:
        return "SALIR / EVITAR", "down", reasons+["Bajo SMA200 con RSI débil y MACD negativo; revisar tesis antes de mantener"]
    if reduced:
        return "REDUCIR / EVITAR", "down", reasons+["Debilidad de estructura; priorizar riesgo y esperar recuperación"]
    if macro != "FAVORABLE":
        if bull:
            return "ESPERAR MACRO", "wait", reasons+["Contexto SPY/QQQ/VIX no habilita nueva entrada"]
        return "ESPERAR", "wait", reasons+["Contexto de mercado no habilita compras agresivas"]
    if bull and entry:
        gate = "Ruptura de máximo 20 ruedas con volumen" if row["breakout"] else "Zona de SMA20 con reacción positiva"
        return "COMPRA CONDICIONAL", "up", reasons+[gate,"Confirmar entrada en diario/4H y ejecutar 2–3 tramos; sin orden automática"]
    if bull:
        return "VIGILAR COMPRA", "up", reasons+["Tendencia favorable, pero falta gatillo de entrada; no perseguir precio"]
    if sc>=54 and p>=m200:
        return "MANTENER / ESPERAR", "hold", reasons+["Estructura no rota; esperar señal nueva para ampliar"]
    return "ESPERAR", "wait", reasons+["No hay confluencia suficiente para entrada"]


def get_prices(symbols: list[str], now:datetime) -> dict[str,pd.DataFrame]:
    import yfinance as yf
    out = {}
    for off in range(0,len(symbols),18):
        subset=symbols[off:off+18]
        for retry in range(2):
            try:
                data=yf.download(subset,period="3y",interval="1d",group_by="ticker",auto_adjust=True,threads=6,progress=False,timeout=25,repair=False)
                if data is None or data.empty:
                    raise ValueError("Lote vacío")
                for sym in subset:
                    try:
                        d=data[sym].copy() if isinstance(data.columns,pd.MultiIndex) else data.copy()
                        if "Close" in d and d["Close"].notna().sum() >= 240:
                            out[sym] = d
                    except (KeyError, TypeError):
                        continue
                break
            except Exception as exc:
                logging.warning("Lote %d, intento %d: %s",off//18+1,retry+1,exc)
                time.sleep(3 * (retry+1))
        logging.info("Descargados %s/%s símbolos",len(out),len(symbols))
        time.sleep(.7)
    return out


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",action="store_true",help="Validar catálogo y cálculos con series artificiales, sin generar cotizaciones")
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    catalog=read_catalog()
    if args.check:
        rng=np.random.default_rng(3)
        idx=pd.bdate_range('2022-01-03',periods=860)
        c=pd.Series(100*np.exp(np.cumsum(rng.normal(.00045,.013,len(idx)))),index=idx)
        t=pd.DataFrame({'Close':c,'High':c*1.01,'Low':c*.99,'Open':c,'Volume':1_000_000},index=idx)
        sample=compute(t,datetime(2026,11,12,20,0,tzinfo=timezone.utc))
        assert sample and 0<=sample['score']<=100
        logging.info("CHECK OK: %d CEDEARs, %d mapeos USA; score ejemplo %s",len(catalog),sum(bool(x['subyacente_usa']) for x in catalog),sample['score'])
        return
    now=datetime.now(timezone.utc)
    symbols=sorted({x['subyacente_usa'] for x in catalog if x['subyacente_usa']} | set(SECTORS.values()) | {'SPY','QQQ','^VIX'})
    frames=get_prices(symbols,now)
    # Catálogo curado: excluimos ETFs y proxies frecuentes de la ponderación accionaria.
    # La clasificación es orientativa; no sustituye confirmación del tipo de instrumento.
    etfs=ETF_SYMBOLS
    nonstocks={x["subyacente_usa"] for x in catalog if x["sector"]=="Índices y ETFs"}
    spy_close=last_complete_daily(frames["SPY"],now)["Close"] if "SPY" in frames else None
    qqq_close=last_complete_daily(frames["QQQ"],now)["Close"] if "QQQ" in frames else None
    technical={}
    for sym,frame in frames.items():
        try:
            v=compute(frame,now,is_stock=(sym not in etfs and sym not in nonstocks),
                      spy_close=spy_close,qqq_close=qqq_close)
            if v:technical[sym]=v
        except Exception as exc:
            logging.warning("Error de cálculo %s: %s",sym,exc)
    healthy=sum(sym in technical for sym in symbols if sym not in {'^VIX'})
    coverage=healthy/max(1,len(symbols)-1)
    if coverage < .60:
        raise SystemExit(f"Datos incompletos: cobertura {coverage:.0%}; no publicar snapshot nuevo. Se conserva la última publicación.")
    spy,qqq,vix = (technical.get(s) for s in ('SPY','QQQ','^VIX'))
    vixvalue=vix['price'] if vix else None
    macro = "NO VERIFICADO"
    if spy and qqq and vixvalue is not None:
        spy_ok = spy['price'] >= spy['ma50']
        qqq_ok = qqq['price'] >= qqq['ma50']
        if spy_ok and qqq_ok and vixvalue < 25:
            macro='FAVORABLE'
        elif (not spy_ok and not qqq_ok) or vixvalue>=30:
            macro='DEFENSIVO'
        else:
            macro='MIXTO'
    def is_fresh(v):
        if not v:return False
        d=datetime.fromisoformat(v['date']).date()
        # 5 días calendario admite finde largo, sin dar por fresco histórico antiguo.
        return 0 <= (now.astimezone(NY_TZ).date()-d).days <= 5
    if not all(is_fresh(v) for v in (spy,qqq,vix)):
        macro='NO VERIFICADO'
    assets=[]
    for item in catalog:
        us=item['subyacente_usa'].strip()
        val=technical.get(us) if us else None
        fresh=is_fresh(val)
        signal,tone,why = get_signal(val,macro,fresh)
        if ENABLE_CAUTION_ENTRIES and val:
            candidate, candidate_tone, note = cautious_signal(val,macro,vixvalue,fresh,signal)
            if candidate != signal:
                signal,tone=candidate,candidate_tone
                if note:why=why+[note]
        if not us:
            signal,tone,why='SIN SUBYACENTE USA','neutral',['No existe mapeo USD estadounidense confiable; no usar ticker homónimo']
        candidate=buy_candidate(val,signal,fresh)
        # Score Oportunidad alto no equivale a COMPRA: sigue en vigilancia.
        if candidate["eligible"] and signal in ("ESPERAR","ESPERAR MACRO","MANTENER / ESPERAR"):
            signal,tone="VIGILAR COMPRA · SCORE","watch"
            why=why+[f"Score Oportunidad {val['rank_score']:.1f}: candidatura desde 62/100. No ejecutar sin confirmar gatillo, riesgo y macro."]
        elif signal.startswith("VIGILAR"):
            tone="watch"
        assets.append({
            'risk_plan_paper':risk_policy(macro,vixvalue),
            'candidate':candidate,
            'ticker':item['cedear'], 'usa':us or None, 'sector':item['sector'],
            'cedear_verificado':False, # Catálogo curado NO sustituye PDF oficial BYMA
            'estado_instrumento':'PENDIENTE VALIDAR RATIO Y LISTADO BYMA',
            'signal':signal,'tone':tone,'reasons':why,'data':val,
            'verificacion':item['observacion'],
            'earnings_is_etf':bool(us and (us in etfs or us in nonstocks))
        })
    # Calendario de balances de TODO el universo: Nasdaq por día (cobertura masiva) + Yahoo por
    # ticker sólo de respaldo + caché entre corridas. Fecha indicativa; "sin dato" nunca se
    # presenta como "sin balance".
    _cal,earnings_coverage=earnings_for_universe(
        assets,now.astimezone(NY_TZ).date(),cache_path=ROOT/".cache"/"earnings.json",
        priority={x["usa"] for x in assets if x.get("usa") and ((x.get("data") or {}).get("score") or 0)>=65})
    earnings_dates={x["usa"]:_cal[norm_symbol(x["usa"])] for x in assets
                    if x.get("usa") and norm_symbol(x["usa"]) in _cal}
    for a in assets:
        sym=a["usa"]
        checked=bool(sym and sym in earnings_dates)
        kind=(a.get("data") or {}).get("asset_kind")
        is_etf=a.get("earnings_is_etf",False) or a.get("sector")=="Índices y ETFs" or (kind is not None and kind!="ACCION")
        a["earnings"]=earnings_dates.get(sym) if checked else None
        a["earnings_status"]=balance_label(a["earnings"],checked,is_etf)
    # Motor unificado en sombra: no cambiar señales operables sin informe
    # antes/después. El audit corre SIEMPRE sobre cada fila propuesta.
    from decision_engine import (decide,audit_consistency,top_five_by_decision,
                                 RULES_VERSION as DECISION_RULES_VERSION)
    # ACTIVACIÓN VERSIONADA: UN score (rank_score) y UN motor de señal.
    # Conservamos señal vieja sólo como diagnóstico no operativo.
    legacy_audit=[]
    proposed=[]
    for item in assets:
        val=item.get("data")
        decision=decide(val,macro,vixvalue,is_fresh(val),item.get("earnings")).public()
        legacy_audit.append({
            "ticker":item["ticker"],"data":val,"score_decision":decision["score_decision"],
            "signal":item["signal"],"vetoes":decision["vetoes"]})
        item["legacy_signal_diagnostic"]=item["signal"]
        item["decision_v2_preview"]=decision
        item["signal"],item["tone"]=decision["signal"],decision["tone"]
        item["reasons"]=list(decision["reasons"])
        item["vetoes"]=list(decision["vetoes"])
        item["score_decision"]=decision["score_decision"]
        item["candidate"]=buy_candidate(val,item["signal"],is_fresh(val))
        if val is not None:
            val["score_decision"]=decision["score_decision"]
        proposed.append({"ticker":item["ticker"],"usa":item.get("usa"),
                         "data":val,"score_decision":decision["score_decision"],
                         "signal":decision["signal"],"vetoes":decision["vetoes"]})
    legacy_violations=audit_consistency(legacy_audit)
    consistency_violations=audit_consistency(proposed)
    if consistency_violations:
        raise RuntimeError("Auditoría del motor ACTIVO falló: "+
                           str(consistency_violations[:20]))
    # Rebotes informativos: estrategia separada, nunca alimenta el Top5
    # de tendencia ni las señales de paper trading vigentes.
    from rebound import scan_rebounds, RULES_VERSION as REBOUND_RULES_VERSION
    rebounds=scan_rebounds(catalog,frames,earnings_dates,now,technical=technical)
    proposed_top5=top_five_by_decision(proposed)
    from watch_ranking import ranked_watchlist
    selection=ranked_watchlist(assets)
    sectors=[]
    sector_audit=[]
    for sector,proxy in SECTORS.items():
        val=technical.get(proxy)
        fresh=is_fresh(val)
        decision=decide(val,macro,vixvalue,fresh).public()
        if val is not None:
            val["score_decision"]=decision["score_decision"]
        candidate=buy_candidate(val,decision["signal"],fresh)
        sectors.append({'sector':sector,'proxy':proxy,
                        'signal':decision["signal"],'tone':decision["tone"],
                        'candidate':candidate,'reasons':list(decision["reasons"]),
                        'vetoes':list(decision["vetoes"]),
                        'score_decision':decision["score_decision"],'data':val})
        sector_audit.append({"ticker":proxy,"data":val,
                             "score_decision":decision["score_decision"],
                             "signal":decision["signal"],"vetoes":decision["vetoes"]})
    sector_violations=audit_consistency(sector_audit)
    if sector_violations:
        raise RuntimeError("Auditoría sectorial ACTIVA falló: "+
                           str(sector_violations[:20]))
    # Afirmación verificable ANTES de escribir el data.json público.
    production_violations=audit_consistency([
        {"ticker":a["ticker"],"data":a.get("data"),"signal":a["signal"],
         "score_decision":a["score_decision"],"vetoes":a["vetoes"]}
        for a in assets])
    if production_violations:
        raise RuntimeError("Publicación bloqueada por violaciones reales: "+
                           str(production_violations[:20]))
    logging.info("Régimen %s; VIX=%s; COMPRA CON PRECAUCIÓN: %d activos / %d sectores; VIGILAR COMPRA · MACRO: %d activos",
                 macro,vixvalue,
                 sum(a['signal']=="COMPRA CON PRECAUCIÓN" for a in assets),
                 sum(s['signal']=="COMPRA CON PRECAUCIÓN" for s in sectors),
                 sum(a['signal']=="VIGILAR COMPRA · MACRO" for a in assets))
    result={
        'meta':{'generated_at_utc':now.isoformat(timespec='seconds'), 'generated_at_ar':now.astimezone(AR_TZ).isoformat(timespec='seconds'),
          'source':SOURCE,'universe_size':len(catalog),'mapped_us':sum(bool(x['subyacente_usa']) for x in catalog),
          'download_coverage':round(coverage*100,1), 'period':'3y / 1d',
          'rules_version':DECISION_RULES_VERSION,
          'staged_rules_version':DECISION_RULES_VERSION,
          'consistency_violations':consistency_violations,
          'production_consistency_violations':production_violations,
          'sectors_consistency_violations':sector_violations,
          'legacy_consistency_violations_diagnostic':legacy_violations,
          'production_consistency_count':len(production_violations),
          'proposed_consistency_count':len(consistency_violations),
          'decision_mode':'UNIFIED ACTIVE · SCORE DE DECISIÓN ÚNICO',
          'paper_version':PAPER_VERSION,
          'rebound_rules_version':REBOUND_RULES_VERSION,
          'rebound_status':'EXPERIMENTAL · PAPER REBOUND DESACTIVADO',
          'paper_rebound':False,
          'earnings_coverage':earnings_coverage,
          'asset_signal_counts':{label:sum(a['signal']==label for a in assets)
                                 for label in sorted({a['signal'] for a in assets})},
          'sector_signal_counts':{label:sum(a['signal']==label for a in sectors)
                                  for label in sorted({a['signal'] for a in sectors})},
          'note':'Score de decisión único = rank_score visible 0–100. Comprar desde 70 con datos verificables y controles de riesgo. Las confirmaciones técnicas ya ponderadas en el score no vetan por sí solas; si son débiles, sólo precaución. >=75 conserva continuación sin gatillo del mismo día salvo deterioro o veto de riesgo. Scores técnico y heredado son diagnósticos y NO habilitan órdenes. Macro bajo SMA50 reduce tamaño, no veto general. Auditoría de señales y sectores = 0 obligatoria. Estrategia versionada, A/B 5 años publicado; no es asesoramiento ni datos BYMA validados.'},
        'macro':{'state':macro,'spy':spy,'qqq':qqq,'vix':vixvalue,
                 'reason':'SPY/QQQ bajo SMA50 exige posición chica y 70% de reserva, no veto general. Sólo macro sin verificar o VIX >=30 deshabilitan nuevas compras. Evaluar contexto y señales individuales.'},
        'assets':assets,'sectors':sectors,'top5':selection,
        'top5_proposed':proposed_top5,
        'rebounds':rebounds,
        'risk_policy_paper':risk_policy(macro,vixvalue)
    }
    # Forward-paper: cada run restaura un ledger previo, nunca inventa fills del pasado.
    if spy is None or not is_fresh(spy):
        raise SystemExit("No hay SPY reciente para cierre de cartera simulada; no reiniciar ledger")
    paper_frames={sym:last_complete_daily(frame,now) for sym,frame in frames.items()}
    latest_day=spy["date"]
    state=load_or_initialize(latest_day,now.isoformat(timespec="seconds"))
    from paper_intraday import download, symbols_for, process as process_intraday, summary as intraday_summary
    # Complete old daily work before the one-time migration; never replay it after migration.
    if not state.get('execution_mode'):
        state=process_ledger(state,paper_frames,assets,macro,vixvalue,latest_day)
        public_summary(state,paper_frames)  # retain last verified daily marks
    intraday_frames=download(symbols_for(state,assets))
    observed_at=datetime.now(timezone.utc)  # actual observation, after downloads
    state=process_intraday(state,intraday_frames,assets,macro,vixvalue,latest_day,observed_at,paper_frames)
    paper_public=intraday_summary(state)
    # The browser accepts signals and ledger only from the same published build.
    result["meta"]["snapshot_id"]=now.isoformat()
    paper_public["snapshot_id"]=result["meta"]["snapshot_id"]
    result["meta"]["paper_snapshot_day"]=latest_day
    result["meta"]["paper_market_data_regressed"]=(latest_day<state["last_daily_session"])
    state_path=ROOT/".paper"/"ledger.json"
    state_path.parent.mkdir(parents=True,exist_ok=True)
    state_tmp=state_path.with_suffix(".json.tmp")
    state_tmp.write_text(json.dumps(state,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    state_tmp.replace(state_path)
    public_path=ROOT/"docs"/"paper.json"
    public_path.write_text(json.dumps(paper_public,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    # Presentation metadata only: no change to decisions, fills or ranking membership.
    from chart_data import publish_charts
    result['meta']['rules'] = presentation_rules()
    result['meta']['charts'] = publish_charts(frames, now, ROOT/'docs'/'charts')
    from score_history import restore, update, publish
    publish(update(restore(), result), result, ROOT)
    result['meta']['completed_at_utc']=datetime.now(timezone.utc).isoformat(timespec='seconds')
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
    tmp.replace(OUT)
    logging.info('Escrito %s (%d activos, %d sectores, cobertura %.0f%%)',OUT,len(assets),len(sectors),coverage*100)

if __name__=='__main__':
    main()
