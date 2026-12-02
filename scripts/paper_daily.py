"""Return the existing ledger to daily execution without replaying intraday fills."""
from copy import deepcopy
from paper_sim import check_ledger, process_ledger, public_summary, equity_at, number

VERSION = "paper-daily-v2"

def process(state, frames, assets, macro, vix, latest_day, observed_at):
    s = deepcopy(state)
    check_ledger(s)
    mode = s.get("execution_mode")
    if mode not in (None, "paper-15m-v1", VERSION):
        raise ValueError("Modo de ejecución desconocido; no reiniciar")
    if mode == "paper-15m-v1":
        # Never replay a daily OHLC containing fills already handled on 15m bars.
        barrier = max(s["last_session"], latest_day)
        s.setdefault("execution_transitions", []).append({
            "from": mode, "to": VERSION, "observed_at": observed_at,
            "session": barrier, "pending_orders": deepcopy(s["orders"]),
        })
        for order in s["orders"]:
            s["cancelled"].append({
                "date": barrier, "usa": order["usa"],
                "reason": "CAMBIO A SEGUIMIENTO DIARIO: reevaluar en próximo cierre",
                "order": deepcopy(order),
            })
        s["orders"] = []
        s["last_session"] = barrier
        s["last_signal_session"] = barrier
        s["daily_transition_session"] = barrier
    s["execution_mode"] = VERSION
    s = process_ledger(s, frames, assets, macro, vix, latest_day)
    # Revalue the transition close, without replaying that day's trades or stops.
    if latest_day == s["last_session"]:
        value, missing = equity_at(s, frames, latest_day)
        point = {"date": latest_day, "equity": number(value),
                 "cash": number(s["cash"]), "unpriced": missing}
        if s["equity_history"] and s["equity_history"][-1]["date"] == latest_day:
            s["equity_history"][-1] = point
        elif not s["equity_history"] or s["equity_history"][-1]["date"] < latest_day:
            s["equity_history"].append(point)
    s["daily_observed_at"] = observed_at
    check_ledger(s)
    return s

def summary(state, frames):
    result = public_summary(state, frames)
    result["execution_mode"] = VERSION
    result["observed_at"] = state["daily_observed_at"]
    result["valuation_session"] = state["last_session"]
    result["daily_transition_session"] = state.get("daily_transition_session")
    result["assumptions"]["entry_rule"] = "Señal al cierre diario; ejecución al OPEN t+1"
    return result
