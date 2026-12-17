"""
Prueba de humo: genera velas sintéticas (random walk) y comprueba que
add_all_indicators() corre sin errores y produce valores razonables.
No sustituye tests con datos reales, solo verifica que el código no
está roto antes de usarlo contra Binance.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src.indicators.indicators import add_all_indicators


def make_synthetic_ohlcv(n=500, seed=42):
    rng = np.random.default_rng(seed)
    returns = rng.normal(0, 0.002, n)
    close = 30000 * np.exp(np.cumsum(returns))

    high = close * (1 + np.abs(rng.normal(0, 0.001, n)))
    low = close * (1 - np.abs(rng.normal(0, 0.001, n)))
    open_ = close * (1 + rng.normal(0, 0.0005, n))
    volume = np.abs(rng.normal(100, 30, n))

    idx = pd.date_range("2025-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=idx,
    )


def main():
    df = make_synthetic_ohlcv()
    result = add_all_indicators(df)

    expected_cols = [
        "ema_20", "ema_50", "ema_200", "rsi_14",
        "macd", "macd_signal", "macd_hist",
        "atr_14", "adx_14", "volume_sma_20", "vwap_20",
    ]
    missing = [c for c in expected_cols if c not in result.columns]
    assert not missing, f"Faltan columnas: {missing}"

    tail = result.dropna().tail(3)
    print("Últimas filas con todos los indicadores calculados:")
    print(tail[["close", "ema_20", "rsi_14", "macd", "atr_14", "adx_14"]])

    # Sanity checks básicos
    assert (result["rsi_14"].dropna().between(0, 100)).all(), "RSI fuera de 0-100"
    assert (result["adx_14"].dropna() >= 0).all(), "ADX negativo"
    assert (result["atr_14"].dropna() >= 0).all(), "ATR negativo"

    print("\nOK: todos los indicadores se calculan y pasan los sanity checks.")


if __name__ == "__main__":
    main()
