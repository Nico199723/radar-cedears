"""Referencia histórica v2 para reproducir comparativas. Fuera de la publicación diaria."""
from __future__ import annotations
import logging
import math
import time
from datetime import datetime
import numpy as np
import pandas as pd
from actualizar import adx, number, read_catalog, last_complete_daily
from radar_features import volume_profile, ranking_score, cautious_signal, top_five, sma21_priority, ranking_stock_21, relative_strength, risk_policy, buy_candidate, legacy_entry_rank
ENABLE_CAUTION_ENTRIES = True

def presentation_rules():
    """Expose existing constants for UI text only; never feed trading decisions."""
    from radar_features import MIN_OPTION_SCORE
    from decision_engine import BUY_FLOOR, PRIORITY_FLOOR
    return {
        'thresholds': {'watch': MIN_OPTION_SCORE, 'buy': BUY_FLOOR, 'priority': PRIORITY_FLOOR},
        'policy_normal': risk_policy('FAVORABLE', 0.0),
        'policy_prudent': risk_policy('DEFENSIVO', 0.0),
    }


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


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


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


