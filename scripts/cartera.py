"""Un libro de caja. Una sola posición por subyacente. Las órdenes nacen al cierre."""
from copy import deepcopy
import math
from statistics import mean
import pandas as pd

from espectro import CFG, TYPES, costs
from paper_sim import check_ledger


def group(sym, sector, cfg):
    return next((g for g, members in cfg["groups"].items() if sym in members), sector)


def migrate(s, cfg):
    if s.get("engine") == cfg["rules_version"]:
        return
    for order in s["orders"]:
        s["cancelled"].append({**order,"cancel_reason":"Cambio de versión, sin ejecutar"})
    s["orders"]=[]
    for sym,p in s["positions"].items():
        p.setdefault("kind","anterior")
        p["hedge"]=sym in cfg["hedges"]
        p["group"]=group(sym,p["sector"],cfg)
        p.setdefault("initial_risk",None)
    s.update(engine=cfg["rules_version"],execution_mode=cfg["execution"],cooldown_until={},
             since=s["last_session"],gross_volume=0.,charges={k:0. for k in ("commission","spread","slippage")})


def mark(p):
    return p["shares"]*p["last_mark"]


def equity(s):
    return s["cash"]+sum(map(mark,s["positions"].values()))


def rebalance_units(s,frames):
    # Un nuevo split o dividendo reexpresa la serie ajustada. Mantener valor y riesgo.
    for sym,p in s["positions"].items():
        base=p.get("adjustment")
        if not base or sym not in frames:
            continue
        close=frames[sym].Close.get(pd.Timestamp(base["day"]))
        if not close or not math.isfinite(close) or close<=0:
            continue
        ratio=float(close)/base["price"]
        if abs(ratio-1)>1e-6:
            p["shares"]/=ratio
            for key in ("last_mark","stop_usd","target"):
                if p.get(key):
                    p[key]*=ratio
            base["price"]=float(close)


def fill(s,p,side,day,stamp,ref,reason,cfg):
    fee,impact=costs(cfg)
    price=ref*(1+impact if side=="BUY" else 1-impact)
    value=p["shares"]*price
    amounts={"commission":value*fee,"spread":ref*p["shares"]*cfg["cost_bps"]["spread_full"]/20000,
             "slippage":ref*p["shares"]*cfg["cost_bps"]["slippage"]/10000}
    for key,cost in amounts.items():
        s["charges"][key]+=cost
    s["gross_volume"]+=value
    net=value*(1+fee if side=="BUY" else 1-fee)
    s["cash"]+=net*(-1 if side=="BUY" else 1)
    s["fills"].append(dict(id=len(s["fills"])+1,date=day,at=stamp,usa=p["usa"],ticker=p["ticker"],
        action="COMPRA" if side=="BUY" else "VENTA",kind=p["kind"],hedge=p["hedge"],
        price_usd=price,reference=ref,shares=p["shares"],amount_usd=net,reason=reason,
        costs=sum(amounts.values()),rules_version=cfg["rules_version"]))
    return net


def buy(s,o,day,stamp,ref,cfg,mode,ratio=1.):
    held=s["positions"]
    sym=o["usa"]
    if sym in held or len(held)>=cfg["max_positions"] or day<=s["cooldown_until"].get(sym,""):
        return False
    fee,impact=costs(cfg)
    paid=ref*(1+impact)
    dist=o["distance"]*ratio
    if not 0<dist<paid:
        return False
    capital=equity(s)
    hedge=o["hedge"]
    budget=cfg["hedge_weight"] if hedge else o["factor"]
    used=sum(mark(p) for p in held.values() if p["hedge"]==hedge)
    related=sum(mark(p) for p in held.values() if p["group"]==o["group"])
    limit=min(s["cash"],capital*cfg["max_weight"],capital*cfg["max_group"]-related,capital*budget-used)
    risk=capital*cfg["risk_trade"]*o["size"]*(1 if hedge else o["factor"])
    shares=min(risk/dist,limit/(paid*(1+fee)))
    if shares*paid<1:
        return False
    p=dict(usa=sym,ticker=o["ticker"],sector=o["sector"],group=o["group"],kind=o["kind"],hedge=hedge,
           signal_day=o["issued_day"],entry_date=day,entry_at=stamp,entry_mode=mode,sessions_held=0,
           stop_usd=paid-dist,shares=shares,target=paid+dist*o["tp_r"],max_hold=o["max_hold"],
           last_mark=ref,last_mark_day=day,initial_risk=shares*dist,beta=o.get("beta"))
    p["spent"]=fill(s,p,"BUY",day,stamp,ref,o["reason"],cfg)
    held[sym]=p
    s["cash"]=max(0,s["cash"])
    return True


def sell(s,sym,day,stamp,ref,reason,calendar,cfg):
    p=s["positions"].pop(sym)
    net=fill(s,p,"SELL",day,stamp,ref,reason,cfg)
    profit=net-p["spent"]
    s["closed_trades"].append(dict(usa=sym,ticker=p["ticker"],sector=p["sector"],entry_date=p["entry_date"],
        exit_date=day,holding_sessions=p["sessions_held"],shares=p["shares"],kind=p["kind"],hedge=p["hedge"],
        cost_usd=p["spent"],proceeds_usd=net,pnl_usd=profit,return_pct=100*profit/p["spent"],
        r=profit/p["initial_risk"] if p.get("initial_risk") else None,
        reason=reason,final=True,rules_version=cfg["rules_version"]))
    if reason.startswith("STOP"):
        future=[x for x in calendar if x>day]
        n=cfg["cooldown"]
        if len(future)<n:
            raise ValueError("Faltan sesiones para el enfriamiento")
        s["cooldown_until"][sym]=future[n-1] if n else day


def plan(s,assets,day,factor,cfg):
    rows={a["usa"]:a for a in assets if a["usa"] and a.get("fresh") and a.get("score_decision") is not None}
    for sym,p in s["positions"].items():
        a=rows.get(sym)
        if not a: continue
        if p.get("target") is None:
            p["target"]=p["spent"]/p["shares"]+a["stop_distance"]*a["tp_r"]
        if a["data"]["exit"] or (p.get("max_hold") and p["sessions_held"]>=p["max_hold"]):
            reason="Salida por puntaje" if a["data"]["exit"] else "Plazo de rebote agotado"
            s["orders"].append(dict(side="SELL",usa=sym,ticker=p["ticker"],issued_day=day,
                                    kind=p["kind"],reason=reason))
    for a in sorted(rows.values(),key=lambda x:(-x["score_decision"],x["ticker"])):
        sym=a["usa"]
        if not a["entry"] or not a["liquid"] or sym in s["positions"]:
            continue
        if day<s["cooldown_until"].get(sym,""):
            continue
        s["orders"].append(dict(side="BUY",usa=sym,ticker=a["ticker"],issued_day=day,kind=a["kind"],
            sector=a["sector"],group=group(sym,a["sector"],cfg),hedge=sym in cfg["hedges"],reason=a["signal"],
            size=a["size_factor"],factor=factor,distance=a["stop_distance"],tp_r=a["tp_r"],
            price=a["data"]["price"],beta=a["data"].get("beta"),max_hold=a["max_hold"]))
    s["last_signal_session"]=day


def settle(s,frames,day,prior,calendar,cfg,quotes=None):
    """Orden t, primer precio observable de t+1. Sin inventar aperturas perdidas."""
    live=quotes is not None
    is_open=not live and cfg["execution"]=="open"
    rows={}
    if live:
        for sym,q in quotes.items():
            stamp=q["at"]
            if q["date"]==day and stamp>s.get("quote_cursors",{}).get(sym,""):
                rows[sym]=(q["price"],stamp)
                s.setdefault("quote_cursors",{})[sym]=stamp
    else:
        for sym in set(s["positions"])|{o["usa"] for o in s["orders"]}:
            if sym in frames and pd.Timestamp(day) in frames[sym].index:
                bar=frames[sym].loc[pd.Timestamp(day)]
                rows[sym]=(float(bar.Open if is_open else bar.Close),"apertura" if is_open else "cierre")
    pending={o["usa"]:o for o in s["orders"] if o["issued_day"]==prior}
    # Primero las salidas. Si stop y objetivo caen dentro de una misma barra, manda el stop.
    def review(sym,opening=False):
        if sym not in rows: return
        p=s["positions"][sym]
        ref,stamp=rows[sym]
        stop,target=p["stop_usd"],p.get("target")
        order=pending.get(sym,{})
        full=not live and (p["entry_date"]!=day or p.get("entry_mode")=="open")
        points=[(ref,ref,ref,stamp)]
        if full:
            bar=frames[sym].loc[pd.Timestamp(day)]
            points=[(float(bar.Open),float(bar.Open),float(bar.Open),"apertura"),
                    (float(bar.Low),float(bar.High),None,"durante rueda")]
        if opening: points=points[:1]
        elif is_open: points=points[1:]
        if not live and not opening: p["sessions_held"]+=1
        for lo,hi,px,at in points:
            hit=lo<=stop or (target and hi>=target)
            if hit:
                sell(s,sym,day,at,px if px is not None else (stop if lo<=stop else target),
                     "STOP ATR" if lo<=stop else "Objetivo alcanzado",calendar,cfg)
                return
            if is_open and at=="apertura" and order.get("side")=="SELL":
                sell(s,sym,day,at,ref,order["reason"],calendar,cfg)
                return
        if opening:
            p["last_mark"]=ref
            return
        if order.get("side")=="SELL":
            sell(s,sym,day,stamp,ref,order["reason"],calendar,cfg)
            return
        p.update(last_mark=ref,last_mark_day=day)
    original=list(s["positions"])
    for sym in original:
        review(sym,opening=is_open)
    kept=[]
    for o in s["orders"]:
        sym=o["usa"]
        if o["issued_day"]!=prior:
            s["cancelled"].append({**o,"cancel_reason":"Venció la rueda siguiente"})
        elif sym not in rows:
            if live: kept.append(o)
            else: s["cancelled"].append({**o,"cancel_reason":"Sin precio verificable"})
        elif o["side"]=="BUY":
            ref,stamp=rows[sym]
            basis=frames[sym].Close.get(pd.Timestamp(prior)) if sym in frames else None
            ratio=float(basis)/o["price"] if basis else 1
            if not buy(s,o,day,stamp,ref,cfg,"open" if is_open else "observed",ratio):
                s["cancelled"].append({**o,"cancel_reason":"Límite de riesgo, caja o enfriamiento"})
    if is_open:
        for sym in list(s["positions"]):
            review(sym)
    s["orders"]=kept
    if not live:
        for sym,p in s["positions"].items():
            if sym in rows:
                close=float(frames[sym].loc[pd.Timestamp(day),"Close"])
                p.update(last_mark=close,last_mark_day=day,adjustment={"day":day,"price":close})
        missing=[k for k,p in s["positions"].items() if p["last_mark_day"]<day]
        s["equity_history"].append(dict(date=day,equity=round(equity(s),2),cash=round(s["cash"],2),unpriced=missing))
        s["last_session"]=day


def process(ledger,frames,assets,factor,calendar,observed_at,live_day=None,quotes=None,cfg=CFG):
    s=deepcopy(ledger)
    check_ledger(s)
    migrate(s,cfg)
    latest=str(frames["SPY"].index[-1].date())
    if latest<s["last_session"]:
        raise ValueError("SPY anterior al libro, se conserva la publicación anterior")
    rebalance_units(s,frames)
    s["execution_mode"]=cfg["execution"]
    for i,day in enumerate(calendar):
        if s["last_session"]<day<=latest:
            if pd.Timestamp(day) not in frames["SPY"].index:
                raise ValueError("Falta una rueda de SPY")
            # En modo observado sin corrida t+1 no ejecutar una entrada con un precio retrospectivo.
            if day<latest and cfg["execution"]=="observed":
                s["cancelled"].extend({**o,"cancel_reason":"Sin corrida observada"} for o in s["orders"])
                s["orders"]=[]
            settle(s,frames,day,calendar[i-1],calendar,cfg)
    if latest>s["last_signal_session"] or (ledger.get("execution_mode") and not ledger.get("engine")):
        plan(s,assets,latest,factor,cfg)
    if live_day and quotes and cfg["execution"]=="observed" and calendar[calendar.index(live_day)-1]==latest:
        settle(s,frames,live_day,latest,calendar,cfg,quotes)
    s["observed_at"]=observed_at
    s["cancelled"]=s["cancelled"][-500:]
    check_ledger(s)
    return s


def summary(s,frames,live_day=None,cfg=CFG):
    start=s["initial_capital"]
    curve=deepcopy(s["equity_history"])
    spy=frames["SPY"].Close
    base=spy.get(pd.Timestamp(curve[0]["date"]))
    for point in curve:
        close=spy.get(pd.Timestamp(point["date"]))
        point["spy"]=round(start*float(close/base),2) if base and close else None
    total=equity(s)
    pos=[]
    for sym,p in s["positions"].items():
        pos.append({k:p.get(k) for k in ("usa","ticker","sector","kind","group","hedge","shares","entry_date",
                     "stop_usd","target","last_mark","last_mark_day","sessions_held","spent","max_hold")} |
                   dict(value=mark(p),pnl_usd=mark(p)-p["spent"],return_pct=100*(mark(p)/p["spent"]-1)))
    def tagged(x):
        return dict(x,kind=x.get("kind","anterior"),hedge=x["usa"] in cfg["hedges"])
    trades=[tagged(x) for x in s["closed_trades"]]
    fills=[tagged(x) for x in s["fills"]]
    hedge=sum(x["pnl_usd"] for x in pos+trades if x["hedge"])
    for x in trades:
        x.pop("tranches",None)
    for x in fills:
        if x["kind"]=="anterior":
            x.update(action="COMPRA" if x["action"].startswith("COMPRA") else "VENTA", reason="Versión anterior")
    latest=curve[-1]
    by_kind=[]
    for kind in TYPES:
        cases=[x for x in trades if x["kind"]==kind and not x["hedge"] and x.get("r") is not None]
        if len(cases)>=cfg["min_cases"]:
            by_kind.append(dict(kind=kind,count=len(cases),r=mean(x["r"] for x in cases),
                                hit=100*mean(x["pnl_usd"]>0 for x in cases),
                                net=mean(x["return_pct"] for x in cases)))
    return dict(by_kind=by_kind,is_simulated=True,initial_capital=start,cash=s["cash"],equity=total,positions=pos,fills=fills,
         closed_trades=trades,pending_orders=s["orders"],equity_history=curve,
         observed_at=s["observed_at"],valuation_session=s["last_session"],execution_mode=s["execution_mode"],
         last_session=s["last_session"],unpriced_symbols=[p["usa"] for p in pos if p["last_mark_day"]<(live_day or s["last_session"])],
         provisional=bool(live_day),charges=s["charges"],costs=sum(s["charges"].values()),since=s["since"],
         turnover_pct=100*s["gross_volume"]/start,hedge_pnl=hedge,core_pnl=total-start-hedge,
         spy_equity=latest["spy"],closed_equity=latest["equity"],return_pct=100*(total/start-1),
         rules_version=cfg["rules_version"],cooldown_until=s["cooldown_until"])
