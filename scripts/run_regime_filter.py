"""
Filtro de régimen PRE-REGISTRADO (un solo criterio, sin ajustar):
solo se permiten entradas cuando ATR14/close está por encima de su
mediana de los últimos 90 días (2160 velas 1h), es decir, volatilidad
no comprimida. Las estrategias y parámetros son los congelados.
Criterio de éxito (fijado antes de mirar): mejora el PF en >=3 de 4
combinaciones en AMBOS periodos, sin bajar de 70 operaciones en el histórico.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import pandas as pd

def pf_stats(trades):
    n = len(trades)
    if n == 0: return 0, 0.0, 0.0, 0.0
    gw = sum(t.pnl for t in trades if t.pnl > 0); gl = -sum(t.pnl for t in trades if t.pnl <= 0)
    return n, (gw / gl if gl > 0 else float("inf")), sum(t.r_multiple for t in trades), sum(t.r_multiple for t in trades) / n

def run(db, label):
    config.DB_PATH = db
    from src.data_layer import storage
    storage.DB_PATH = db
    from src.indicators.indicators import add_all_indicators
    from src.strategies import trend_following, breakout
    from src.backtest.engine import run_backtest
    out = []
    for sym in ("BTCUSDT", "ETHUSDT"):
        df = add_all_indicators(storage.load_ohlcv(sym, "1h")).dropna(subset=["ema_200", "adx_14"])
        atrp = df["atr_14"] / df["close"]
        ok = atrp > atrp.rolling(2160, min_periods=500).median()
        tf = config.FROZEN_TREND_FOLLOWING_PARAMS[sym]; bo = config.FROZEN_BREAKOUT_PARAMS[sym]
        sigs = {
            "TF": (trend_following.generate_signals(df, adx_threshold=tf["adx_threshold"]), tf["atr_stop_mult"]),
            "BO": (breakout.generate_signals(df, range_period=bo["range_period"], volume_mult=bo["volume_mult"]), bo["atr_stop_mult"]),
        }
        for name, (sig, m) in sigs.items():
            base = run_backtest(df, sig, atr_stop_mult=m, starting_capital=config.STARTING_CAPITAL).trades
            filt = run_backtest(df, sig & ok, atr_stop_mult=m, starting_capital=config.STARTING_CAPITAL).trades
            out.append((label, f"{name} {sym[:3]}", pf_stats([t for t in base if t.exit_reason != "end_of_data"]),
                        pf_stats([t for t in filt if t.exit_reason != "end_of_data"])))
    return out

rows = run("db/history_pre2023.sqlite", "2017-2023") + run("db/market_data.sqlite", "2023-2026")
print(f"{'Periodo':<10}{'Combo':<9}{'SIN filtro: n / PF / R':<26}{'CON filtro: n / PF / R':<26}")
for p, c, b, f in rows:
    print(f"{p:<10}{c:<9}{b[0]:>4} / {b[1]:>4.2f} / {b[2]:>+6.1f}      {f[0]:>4} / {f[1]:>4.2f} / {f[2]:>+6.1f}")
better = {}
for p, c, b, f in rows:
    better.setdefault(p, []).append(f[1] > b[1])
print({p: sum(v) for p, v in better.items()}, "de 4 mejoran PF")
