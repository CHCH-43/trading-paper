"""
Demo de Fase 5: puntúa cada señal real detectada en el periodo
out-of-sample (para las 4 combinaciones ya validadas), y muestra el
desglose junto al resultado real de esa operación (que ya conocemos,
por venir del backtest hecho en Fase 4) — para comprobar visualmente
que el score tiene sentido: las señales que mejor puntúan no deberían
ir sistemáticamente peor que las que puntúan bajo.

Nota: esto es solo diagnóstico. El score en producción se calcularía
en tiempo real sobre la vela más reciente, no en retrospectiva.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from config import FROZEN_TREND_FOLLOWING_PARAMS, FROZEN_BREAKOUT_PARAMS
from scripts.run_out_of_sample import load_out_of_sample
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
from src.scoring.scoring import score_trend_following_signal, score_breakout_signal


def demo_trend_following(symbol: str):
    params = FROZEN_TREND_FOLLOWING_PARAMS[symbol]
    df = load_out_of_sample(symbol, "1h")
    signals = trend_following.generate_signals(df, adx_threshold=params["adx_threshold"])
    result = run_backtest(df, signals, atr_stop_mult=params["atr_stop_mult"])

    print(f"\n=== Trend Following | {symbol} — señales puntuadas vs resultado real ===")
    for trade in result.trades:
        row = df.loc[trade.entry_time - pd.Timedelta(hours=1)] if False else None
        # la señal se detectó en la vela ANTERIOR a la entrada (ejecución en la apertura siguiente)
        entry_pos = df.index.get_loc(trade.entry_time)
        signal_row = df.iloc[entry_pos - 1]
        score = score_trend_following_signal(symbol, signal_row)
        print(f"  {signal_row.name.date()} | score {score.total:>5.1f} ({score.band:<8}) "
              f"[historial {score.track_record_points:.0f} + calidad {score.signal_quality_points:.0f}] "
              f"| ADX={score.quality_factors['adx_actual']} | resultado real: R={trade.r_multiple:.2f}")


def demo_breakout(symbol: str):
    params = FROZEN_BREAKOUT_PARAMS[symbol]
    df = load_out_of_sample(symbol, "1h")
    signals = breakout.generate_signals(df, range_period=params["range_period"], volume_mult=params["volume_mult"])
    prior_high = breakout.prior_high_series(df, params["range_period"])
    result = run_backtest(df, signals, atr_stop_mult=params["atr_stop_mult"])

    print(f"\n=== Breakout | {symbol} — señales puntuadas vs resultado real ===")
    for trade in result.trades:
        entry_pos = df.index.get_loc(trade.entry_time)
        signal_row = df.iloc[entry_pos - 1]
        ph = prior_high.iloc[entry_pos - 1]
        score = score_breakout_signal(symbol, signal_row, ph)
        print(f"  {signal_row.name.date()} | score {score.total:>5.1f} ({score.band:<8}) "
              f"[historial {score.track_record_points:.0f} + calidad {score.signal_quality_points:.0f}] "
              f"| vol_ratio={score.quality_factors['volume_ratio']} | resultado real: R={trade.r_multiple:.2f}")


if __name__ == "__main__":
    for symbol in ["BTCUSDT", "ETHUSDT"]:
        demo_trend_following(symbol)
    for symbol in ["BTCUSDT", "ETHUSDT"]:
        demo_breakout(symbol)
