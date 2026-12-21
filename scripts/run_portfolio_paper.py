"""
Paper trading de la CARTERA completa (reglas congeladas, sin dinero real).

- 8 criptos (BTC, ETH con sus parámetros; BNB, SOL, XRP, ADA, LINK, LTC con los de BTC).
- Trend Following + Breakout, 1h. Riesgo 0,5 % del capital actual por operación,
  1 posición por activo, máximo 6 abiertas. Capital de partida = 100.
- Forward test desde config.FORWARD_TEST_START. Sin estado: se recalcula todo cada vez.

Salida: docs/data/status.json (lo lee el panel) y docs/reports/*.md (resúmenes semanal/mensual).
Uso: python scripts/run_portfolio_paper.py
"""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config
config.DB_PATH = "db/portfolio_paper.sqlite"
import pandas as pd
from src.data_layer import storage
from src.data_layer.binance_client import fetch_klines, BinanceClientError
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout, ensemble_daily
from src.backtest.engine import run_backtest

SYMBOLS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "LTCUSDT"]
MAX_OPEN, RISK = 6, config.RISK_PER_TRADE
FWD = pd.Timestamp(config.FORWARD_TEST_START, tz="UTC")
OVERLAP = 3 * 3600


def update_data(sym):
    end = datetime.now(timezone.utc)
    last = storage.get_last_open_time(sym, "1h")
    start = end - timedelta(days=config.DEFAULT_HISTORY_DAYS) if last is None else \
        datetime.fromtimestamp(last / 1000 - OVERLAP, tz=timezone.utc)
    try:
        storage.save_klines(sym, "1h", fetch_klines(sym, "1h", start, end))
        return True
    except BinanceClientError as exc:
        print(f"  [datos] ERROR {sym}: {exc}")
        return False


def collect():
    closed, opened, last_prices, data_ok = [], [], {}, {}
    for sym in SYMBOLS:
        data_ok[sym] = update_data(sym)
        df = add_all_indicators(storage.load_ohlcv(sym, "1h")).dropna(subset=["ema_200", "adx_14"])
        last_prices[sym] = (float(df["close"].iloc[-1]), df.index[-1])
        tfp = config.FROZEN_TREND_FOLLOWING_PARAMS.get(sym, config.FROZEN_TREND_FOLLOWING_PARAMS["BTCUSDT"])
        bop = config.FROZEN_BREAKOUT_PARAMS.get(sym, config.FROZEN_BREAKOUT_PARAMS["BTCUSDT"])
        for name, sig, m in (
            ("TF", trend_following.generate_signals(df, adx_threshold=tfp["adx_threshold"]), tfp["atr_stop_mult"]),
            ("BO", breakout.generate_signals(df, range_period=bop["range_period"], volume_mult=bop["volume_mult"]), bop["atr_stop_mult"]),
        ):
            for t in run_backtest(df, sig, atr_stop_mult=m, starting_capital=config.STARTING_CAPITAL).trades:
                if t.entry_time < FWD:
                    continue
                rec = dict(sym=sym, strat=name, entry=t.entry_time, entry_price=t.entry_price, stop=t.stop_price)
                if t.exit_reason == "end_of_data":
                    px = last_prices[sym][0]
                    rec["r_open"] = (px - t.entry_price) / (t.entry_price - t.stop_price)
                    rec["price"] = px
                    opened.append(rec)
                else:
                    rec.update(exit=t.exit_time, exit_price=t.exit_price, reason=t.exit_reason, r=t.r_multiple)
                    closed.append(rec)
    return closed, opened, last_prices, data_ok


def simulate(closed, opened):
    """Cartera con capital único. Devuelve curva (realizada), tomadas, descartadas, capital final, aceptadas."""
    ev = []
    for r in closed: ev += [(r["entry"], 1, "c", r), (r["exit"], 0, "c", r)]
    for r in opened: ev.append((r["entry"], 1, "o", r))
    ev.sort(key=lambda e: (e[0], e[1]))
    cap, cap_at, pos, curve, skipped, taken = 100.0, {}, [], [], [], 0
    for ts, k, kind, r in ev:
        if k == 0:
            if id(r) in cap_at:
                r["pnl_pct"] = RISK * r["r"] * 100 * cap_at[id(r)] / cap
                cap += RISK * cap_at[id(r)] * r["r"]
                pos = [p for p in pos if p is not r]
                curve.append((ts, cap))
        else:
            if len(pos) < MAX_OPEN and all(p["sym"] != r["sym"] for p in pos):
                cap_at[id(r)] = cap; pos.append(r); r["taken"] = True; taken += 1
            else:
                r["taken"] = False; skipped.append(r)
    unreal = sum(RISK * cap_at[id(r)] * r["r_open"] for r in opened if r.get("taken"))
    return curve, taken, skipped, cap, unreal


def period_report(title, closed_taken, a, b):
    sel = [r for r in closed_taken if a <= r["exit"] < b]
    n = len(sel); w = [r for r in sel if r["r"] > 0]
    lines = [f"## {title}", f"- Operaciones cerradas: {n}" + (f" | ganadoras {len(w)} ({100*len(w)/n:.0f}%)" if n else ""),
             f"- R total: {sum(r['r'] for r in sel):+.1f}" if n else "- Sin operaciones cerradas."]
    for key in ("sym", "strat"):
        g = {}
        for r in sel: g.setdefault(r[key], []).append(r["r"])
        if g: lines.append(f"- Por {'activo' if key=='sym' else 'estrategia'}: " + ", ".join(f"{k} {len(v)} ops {sum(v):+.1f}R" for k, v in sorted(g.items())))
    return "\n".join(lines)


def daily_ensemble_block():
    """Bloque 2: ensemble diario (réplica Zarattini et al.). Dos escalas de riesgo, solo informativas: 25 % (publicada) y 60 %."""
    px = {}
    for sym in SYMBOLS:
        c = storage.load_ohlcv(sym, "1h")["close"].resample("1D").last().dropna()
        if len(c) and c.index[-1].normalize() >= pd.Timestamp.now(tz="UTC").normalize():
            c = c.iloc[:-1]                      # día incompleto fuera
        px[sym] = c
    P = pd.DataFrame(px).sort_index()
    start = FWD.normalize()
    out = {}
    for name, vt in (("vol25", 0.25), ("vol60", 0.60)):
        W = ensemble_daily.target_weights(P, vt)
        net = ensemble_daily.net_returns(P, W)
        r = net[net.index > start]
        entry_cost = W.loc[start].sum() * ensemble_daily.COST_PER_SIDE if start in W.index else 0.0
        eq = 100 * (1 - entry_cost) * (1 + r).cumprod()
        dd = float((eq / eq.cummax().clip(lower=100) - 1).min()) if len(eq) else 0.0
        last = W.iloc[-1]
        out[name] = {
            "capital": round(float(eq.iloc[-1]), 2) if len(eq) else 100.0,
            "return_pct": round(float(eq.iloc[-1] - 100), 2) if len(eq) else 0.0,
            "max_drawdown_pct": round(dd * 100, 2),
            "exposure_pct": round(float(last.sum()) * 100, 1),
            "weights_pct": {k: round(float(v) * 100, 2) for k, v in last.items()},
            "last_day": P.index[-1].isoformat(),
            "curve": [[t.isoformat(), round(float(v), 3)] for t, v in eq.items()][-400:],
        }
    return out


INDEX_FWD = pd.Timestamp("2026-12-18")          # inicio fijo del forward test del Bloque 3
INDEX_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQCOM"


_INDEX_CACHE = {}


def _fred_api(key):
    """CSV (fecha, valor) desde la API oficial de FRED. Los errores no incluyen la URL para no publicar la clave."""
    import urllib.error, urllib.parse, urllib.request
    q = urllib.parse.urlencode({"series_id": "NASDAQCOM", "api_key": key, "file_type": "json"})
    req = urllib.request.Request("https://api.stlouisfed.org/fred/series/observations?" + q, headers={"User-Agent": "paper-trading-bot"})
    try:
        obs = json.loads(urllib.request.urlopen(req, timeout=60).read())["observations"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"API FRED: HTTP {e.code}") from None
    except Exception as e:
        raise RuntimeError(f"API FRED: {type(e).__name__}") from None
    return "date,NASDAQCOM\n" + "".join(f"{o['date']},{o['value']}\n" for o in obs)


def _load_index():
    """Cierres diarios del Nasdaq Composite (FRED). INDEX_CSV permite probar con un fichero local. Una sola descarga por ejecución."""
    if "c" in _INDEX_CACHE:
        return _INDEX_CACHE["c"]
    import io, os, urllib.request
    path = os.environ.get("INDEX_CSV")
    key = os.environ.get("FRED_API_KEY", "").strip()
    if path:
        raw = open(path).read()
    elif key:
        raw = _fred_api(key)
    else:
        req = urllib.request.Request(INDEX_URL, headers={"User-Agent": "paper-trading-bot"})
        raw = urllib.request.urlopen(req, timeout=60).read().decode()
    d = pd.read_csv(io.StringIO(raw))
    c = pd.Series(pd.to_numeric(d.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(d.iloc[:, 0]).values)
    _INDEX_CACHE["c"] = c.dropna().sort_index()
    return _INDEX_CACHE["c"]


def index_block():
    """Bloque 3: tendencia en el Nasdaq Composite. C es la candidata; A y B, referencias; comprar y mantener, comparación."""
    from src.strategies import index_trend as it
    c = _load_index()
    W = {"C": it.w_C(c), "A": it.w_A(c), "B": it.w_B(c)}
    names = {"C": "C · SMA200 + vol 12 %", "A": "A · SMA200", "B": "B · gradual 50/100/200"}
    base = INDEX_FWD - pd.Timedelta(days=1)
    out = {"series": "NASDAQCOM (FRED)", "forward_start": INDEX_FWD.date().isoformat(), "last_close_date": c.index[-1].date().isoformat(),
           "last_close": round(float(c.iloc[-1]), 2), "sma200": round(float(c.rolling(200).mean().iloc[-1]), 2), "stale": False, "strategies": {}}
    def pack(name, r, w):
        eq = 100 * (1 + r).cumprod()
        dd = float((eq / eq.cummax().clip(lower=100) - 1).min()) if len(eq) else 0.0
        return {"name": name, "capital": round(float(eq.iloc[-1]), 2) if len(eq) else 100.0,
                "return_pct": round(float(eq.iloc[-1] - 100), 2) if len(eq) else 0.0, "max_drawdown_pct": round(dd * 100, 2),
                "weight_pct": None if w is None else round(float(w.fillna(0).iloc[-1]) * 100, 1),
                "curve": [[t.date().isoformat(), round(float(v), 3)] for t, v in eq.items()][-400:]}
    for k, w in W.items():
        r = it.net_returns(c, w); r = r[r.index > base]
        out["strategies"][k] = pack(names[k], r, w)
    r = c.pct_change().fillna(0); r = r[r.index > base]
    out["strategies"]["BH"] = pack("Comprar y mantener", r, None)
    return out


def index_block_safe(prev):
    try:
        return index_block()
    except Exception as e:                      # sin red o formato distinto: se conserva lo último conocido
        old = (prev or {}).get("indices")
        if old:
            old["stale"] = True; old["error"] = str(e)[:120]; return old
        return {"error": str(e)[:120], "stale": True, "strategies": {}}


def candidates_block(prev=None):
    """Bloque 4: cuatro candidatas nuevas en vigilancia (PREREGISTRO_CANDIDATAS.md). Reglas fijas; solo papel."""
    from src.strategies import candidates as cd
    base = INDEX_FWD - pd.Timedelta(days=1)
    def crypto_daily(sym):
        c = storage.load_ohlcv(sym, "1h")["close"].resample("1D").last().dropna()
        if len(c) and c.index[-1].normalize() >= pd.Timestamp.now(tz="UTC").normalize():
            c = c.iloc[:-1]
        c = c.copy(); c.index = c.index.tz_localize(None) if c.index.tz is not None else c.index
        return c
    try:
        ndq, err = _load_index(), None
    except Exception as e:                      # FRED caído: las de cripto (Binance) se siguen calculando
        ndq, err = None, str(e)[:120]
    old = {v["id"]: v for v in ((prev or {}).get("candidates") or {}).get("items", [])}
    btc = crypto_daily("BTCUSDT"); eth = crypto_daily("ETHUSDT")
    specs = [("N1", "N1 · Momentum 12 meses", "Nasdaq Composite", ndq, None if ndq is None else cd.w_n1(ndq), cd.COST_IDX),
             ("E1", "E1 · Ensemble diario", "Nasdaq Composite", ndq, None if ndq is None else cd.w_e1(ndq), cd.COST_IDX),
             ("P1", "P1 · Vol-target 15 %", "Nasdaq Composite", ndq, None if ndq is None else cd.w_p1(ndq), cd.COST_IDX),
             ("P2", "P2 · Momentum 12m y SMA200", "Nasdaq Composite", ndq, None if ndq is None else cd.w_p2(ndq), cd.COST_IDX),
             ("P3", "P3 · BTC momentum 90d + vol", "BTC", btc, cd.w_crypto_mom(btc), cd.COST_CRYPTO),
             ("P4", "P4 · ETH momentum 90d + vol", "ETH", eth, cd.w_crypto_mom(eth), cd.COST_CRYPTO),
             ("N3", "N3 · BTC tendencia + vol", "BTC", btc, cd.w_crypto(btc), cd.COST_CRYPTO),
             ("N4", "N4 · ETH tendencia + vol", "ETH", eth, cd.w_crypto(eth), cd.COST_CRYPTO)]
    items = []
    for cid, name, market, c, w, cost in specs:
        if c is None:                           # sin índice: se conserva lo último conocido
            if cid in old:
                items.append(old[cid])
            continue
        r = cd.net_returns(c, w, cost); r = r[r.index > base]
        w0 = w.fillna(0); wb = float(w0[w0.index <= base].iloc[-1]) if (w0.index <= base).any() else 0.0
        eq = 100 * (1 - wb * cost) * (1 + r).cumprod()
        dd = float((eq / eq.cummax().clip(lower=100) - 1).min()) if len(eq) else 0.0
        items.append({"id": cid, "name": name, "market": market, "hist": cd.HIST[cid],
                      "capital": round(float(eq.iloc[-1]), 2) if len(eq) else round(100 * (1 - wb * cost), 2),
                      "return_pct": round(float(eq.iloc[-1] - 100), 2) if len(eq) else round(-wb * cost * 100, 2),
                      "max_drawdown_pct": round(dd * 100, 2), "weight_pct": round(float(w0.iloc[-1]) * 100, 1),
                      "start_weight_pct": round(wb * 100, 1), "last_date": c.index[-1].date().isoformat(),
                      "curve": [[t.date().isoformat(), round(float(v), 3)] for t, v in eq.items()][-400:]})
    out = {"forward_start": INDEX_FWD.date().isoformat(), "stale": err is not None, "items": items}
    if err:
        out["error"] = err
    return out


def candidates_block_safe(prev):
    try:
        return candidates_block(prev)
    except Exception as e:
        old = (prev or {}).get("candidates")
        if old:
            old["stale"] = True; old["error"] = str(e)[:120]; return old
        return {"error": str(e)[:120], "stale": True, "items": []}


def btc_summary():
    """Precio y tendencia de BTC, solo informativo (no lo usa ninguna estrategia).
    Alcista: precio y SMA50 por encima de la SMA200 diaria; bajista: ambos por debajo; mixta: el resto."""
    h = storage.load_ohlcv("BTCUSDT", "1h")["close"]
    price, now = float(h.iloc[-1]), h.index[-1]
    d = h.resample("1D").last().dropna()
    d = d[d.index < now.normalize()]                  # solo días cerrados
    sma50, sma200 = float(d.tail(50).mean()), float(d.tail(200).mean())
    trend = "alcista" if price > sma200 and sma50 > sma200 else "bajista" if price < sma200 and sma50 < sma200 else "mixta"
    chg = lambda hours: round(float(price / h[h.index <= now - pd.Timedelta(hours=hours)].iloc[-1] - 1) * 100, 2)
    return {"price": round(price, 2), "change_24h_pct": chg(24), "change_7d_pct": chg(168),
            "sma50": round(sma50, 2), "sma200": round(sma200, 2), "trend": trend}


def _prev_status():
    try:
        return json.loads((ROOT / "docs" / "data" / "status.json").read_text())
    except Exception:
        return None


def main():
    storage.init_db()
    closed, opened, last_prices, data_ok = collect()
    curve, taken, skipped, cap, unreal = simulate(closed, opened)
    now = datetime.now(timezone.utc)
    taken_closed = sorted([r for r in closed if r.get("taken")], key=lambda r: r["exit"])
    eq = pd.Series({t: c for t, c in curve}) if curve else pd.Series([100.0])
    dd = float((eq / eq.cummax() - 1).min()) if len(eq) else 0.0
    wins = [r for r in taken_closed if r["r"] > 0]
    gw = sum(r["r"] for r in wins); gl = -sum(r["r"] for r in taken_closed if r["r"] <= 0)

    def ser(r, kind):
        d = {k: (v.isoformat() if isinstance(v, pd.Timestamp) else v) for k, v in r.items() if k != "taken"}
        d["kind"] = kind; return d

    status = {
        "generated_utc": now.isoformat(timespec="seconds"),
        "forward_start_utc": FWD.isoformat(),
        "rules": {"risk_pct": RISK * 100, "max_open": MAX_OPEN, "symbols": SYMBOLS, "dinero_real": False},
        "capital": {"start": 100.0, "realized": round(cap, 2), "with_open": round(cap + unreal, 2),
                    "return_pct": round(cap + unreal - 100, 2), "max_drawdown_realized_pct": round(dd * 100, 2)},
        "stats": {"closed_taken": len(taken_closed), "wins": len(wins),
                  "win_rate_pct": round(100 * len(wins) / len(taken_closed), 1) if taken_closed else None,
                  "r_total": round(sum(r["r"] for r in taken_closed), 2),
                  "profit_factor_R": round(gw / gl, 2) if gl > 0 else None,
                  "signals_skipped_no_slot": len(skipped)},
        "open_positions": [ser(r, "open") for r in opened if r.get("taken")],
        "recent_trades": [ser(r, "closed") for r in taken_closed[-15:]][::-1],
        "data": {s: {"last_candle_utc": last_prices[s][1].isoformat(), "last_price": last_prices[s][0], "ok": data_ok[s]} for s in SYMBOLS},
        "equity_curve": [[t.isoformat(), round(c, 3)] for t, c in curve][-400:],
        "btc": btc_summary(),
        "daily_ensemble": daily_ensemble_block(),
        "indices": index_block_safe(_prev_status()),
        "candidates": candidates_block_safe(_prev_status()),
    }
    out = ROOT / "docs" / "data"; out.mkdir(parents=True, exist_ok=True)
    (out / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1))

    # Resúmenes semanal / mensual (se regeneran enteros en cada ejecución)
    rep = ROOT / "docs" / "reports"; (rep / "weekly").mkdir(parents=True, exist_ok=True); (rep / "monthly").mkdir(parents=True, exist_ok=True)
    head = (f"# Paper trading cartera cripto — generado {now:%Y-%m-%d %H:%M} UTC\n\n"
            f"Inicio forward test: {FWD:%Y-%m-%d %H:%M} UTC | Reglas congeladas: 8 activos, TF+BO 1h, riesgo 0,5 %, máx. 6 abiertas. Sin dinero real.\n\n"
            f"**Capital (base 100):** {cap+unreal:.2f} ({cap+unreal-100:+.2f} %) | realizado {cap:.2f} | caída máx. realizada {dd*100:.1f} %\n"
            f"**Operaciones cerradas:** {len(taken_closed)} | ganadoras {len(wins)} | R total {sum(r['r'] for r in taken_closed):+.1f} | señales descartadas por falta de hueco: {len(skipped)}\n"
            f"**Posiciones abiertas:** " + (", ".join(f"{r['strat']} {r['sym']} desde {r['entry']:%Y-%m-%d} ({r['r_open']:+.1f}R)" for r in opened if r.get('taken')) or "ninguna") + "\n\n")
    wk0 = FWD.normalize() - pd.Timedelta(days=FWD.weekday())
    w = wk0; weekly = []
    while w <= pd.Timestamp(now):
        iso = w.isocalendar(); name = f"{iso[0]}-W{iso[1]:02d}"
        txt = period_report(f"Semana {name} ({w:%d/%m} a {(w+pd.Timedelta(days=6)):%d/%m})", taken_closed, w, w + pd.Timedelta(days=7))
        (rep / "weekly" / f"{name}.md").write_text(head + txt + "\n"); weekly.append(txt); w += pd.Timedelta(days=7)
    m = FWD.normalize().replace(day=1); monthly = []
    while m <= pd.Timestamp(now):
        nxt = (m + pd.Timedelta(days=32)).replace(day=1)
        txt = period_report(f"Mes {m:%Y-%m}", taken_closed, m, nxt)
        (rep / "monthly" / f"{m:%Y-%m}.md").write_text(head + txt + "\n"); monthly.append(txt); m = nxt
    de = status["daily_ensemble"]
    head += (f"**Bloque 2 (ensemble diario, réplica Zarattini et al.):** capital {de['vol25']['capital']} ({de['vol25']['return_pct']:+.2f} %) con objetivo de volatilidad 25 % "
             f"y {de['vol60']['capital']} ({de['vol60']['return_pct']:+.2f} %) con 60 %; exposición actual {de['vol25']['exposure_pct']} % / {de['vol60']['exposure_pct']} %.\n\n")
    ix = status.get("indices", {}).get("strategies", {})
    if ix:
        st = status["indices"]
        head += (f"**Bloque 3 (índice Nasdaq Composite, desde {st['forward_start']}):** " + " | ".join(f"{v['name']} {v['capital']} ({v['return_pct']:+.2f} %, peso hoy {v['weight_pct'] if v['weight_pct'] is not None else '100'} %)" for v in ix.values())
                 + f". Último cierre {st.get('last_close_date')}" + (" (datos antiguos: no se pudo actualizar)" if st.get("stale") else "") + ".\n\n")
    cs = status.get("candidates", {})
    if cs.get("items"):
        head += ("**Bloque 4 (candidatas en vigilancia, desde " + cs["forward_start"] + "):** " + " | ".join(
            f"{v['name']} {v['capital']} ({v['return_pct']:+.2f} %, peso hoy {v['weight_pct']} %, histórico {'pasa' if v['hist']['pasa'] else ('falla 1 criterio' if v['hist'].get('fallos')==1 else 'no pasa')})" for v in cs["items"])
            + (" (Nasdaq con datos antiguos: no se pudo actualizar)" if cs.get("stale") else "") + ".\n\n")
    (rep / "latest.md").write_text(head + "\n\n".join(weekly[-4:]) + "\n\n" + "\n\n".join(monthly[-3:]) + "\n")
    s = status["capital"]
    print(f"Cartera: capital {s['with_open']} ({s['return_pct']:+.2f} %), caída máx. {s['max_drawdown_realized_pct']} %, "
          f"{len(taken_closed)} cerradas, {len(wins)} ganadoras, {len(status['open_positions'])} abiertas, {len(skipped)} descartadas")


if __name__ == "__main__":
    main()
