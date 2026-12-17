"""
Simulación de CARTERA con capital único (reglas fijadas antes de ver el resultado):
- Universo: BTC, ETH (parámetros propios congelados) + BNB, SOL, XRP, ADA, LINK, LTC (parámetros de BTC).
- Estrategias: Trend Following y Breakout, 1h, desde 2020-01-01.
- Riesgo 0,5 % del capital ACTUAL por operación; máximo 1 posición por activo; máximo N posiciones abiertas
  (principal N=6, es decir riesgo total <= 3 %). Si no hay hueco, la señal se descarta (orden cronológico).
- Cada operación aporta su R neto de costes del motor: capital += riesgo% * capital_entrada * R.
Uso: python scripts/run_portfolio_sim.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import pandas as pd
from src.data_layer import storage
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest

START = pd.Timestamp("2020-01-01", tz="UTC")

def load(sym):
    parts = []
    for db in ("db/universe.sqlite", "db/history_pre2023.sqlite", "db/market_data.sqlite"):
        storage.DB_PATH = db; config.DB_PATH = db
        try:
            d = storage.load_ohlcv(sym, "1h")
            if len(d): parts.append(d)
        except Exception:
            pass
    d = pd.concat(parts)
    d = d[~d.index.duplicated(keep="last")].sort_index()
    return d[d.index >= START - pd.Timedelta(days=60)]

def collect():
    trades = []
    for sym in ["BTCUSDT","ETHUSDT","BNBUSDT","SOLUSDT","XRPUSDT","ADAUSDT","LINKUSDT","LTCUSDT"]:
        df = add_all_indicators(load(sym)).dropna(subset=["ema_200","adx_14"])
        tfp = config.FROZEN_TREND_FOLLOWING_PARAMS.get(sym, config.FROZEN_TREND_FOLLOWING_PARAMS["BTCUSDT"])
        bop = config.FROZEN_BREAKOUT_PARAMS.get(sym, config.FROZEN_BREAKOUT_PARAMS["BTCUSDT"])
        for name, sig, m in (("TF", trend_following.generate_signals(df, adx_threshold=tfp["adx_threshold"]), tfp["atr_stop_mult"]),
                             ("BO", breakout.generate_signals(df, range_period=bop["range_period"], volume_mult=bop["volume_mult"]), bop["atr_stop_mult"])):
            for t in run_backtest(df, sig, atr_stop_mult=m, starting_capital=config.STARTING_CAPITAL).trades:
                if t.exit_reason == "end_of_data" or t.entry_time < START: continue
                trades.append((t.entry_time, t.exit_time, sym, name, t.r_multiple))
    return sorted(trades, key=lambda x: (x[0], x[3]))

def simulate(trades, max_open, risk=0.005):
    cap = 1.0; open_pos = []; taken = 0; skipped = 0; curve = []
    events = []
    for tr in trades:
        events.append((tr[0], 1, tr)); events.append((tr[1], 0, tr))
    events.sort(key=lambda e: (e[0], e[1]))   # a igualdad de hora, primero cierres
    accepted = {}
    for ts, kind, tr in events:
        if kind == 0:
            if id(tr) in accepted:
                cap += risk * accepted.pop(id(tr)) * tr[4]
                open_pos = [p for p in open_pos if p is not tr]
                curve.append((ts, cap))
        else:
            if len(open_pos) < max_open and all(p[2] != tr[2] for p in open_pos):
                accepted[id(tr)] = cap; open_pos.append(tr); taken += 1
            else:
                skipped += 1
    s = pd.Series({t: c for t, c in curve})
    return s, taken, skipped

trades = collect()
print(f"Operaciones candidatas: {len(trades)}")
for N in (3, 6, 8):
    s, taken, skipped = simulate(trades, N)
    yrs = (s.index[-1] - pd.Timestamp("2020-01-01", tz="UTC")).days / 365.25
    dd = (s / s.cummax() - 1).min()
    ann = s.iloc[-1] ** (1 / yrs) - 1
    print(f"\nN máx posiciones = {N}: tomadas {taken}, descartadas {skipped} | capital x{s.iloc[-1]:.2f} | anual {ann*100:.1f}% | caída máx (realizada) {dd*100:.1f}% | rent/caída {ann/abs(dd):.2f}")
    if N == 6:
        y = s.groupby(s.index.year).last()
        prev = 1.0
        print("  Año     Rentabilidad")
        for yr, v in y.items():
            print(f"  {yr}   {100*(v/prev-1):+6.1f}%"); prev = v
        q = s[s.index >= pd.Timestamp("2026-09-16", tz="UTC")]
        if len(q): print(f"  Desde 16-sep-2026: {100*(q.iloc[-1]/s[s.index < pd.Timestamp('2026-09-16', tz='UTC')].iloc[-1]-1):+.1f}%")
