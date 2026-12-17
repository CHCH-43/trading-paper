"""
Script de verificación de calidad de datos.

Antes de calcular un solo indicador o backtest, hay que confirmar que
los datos son fiables: sin huecos inesperados, sin duplicados, sin
velas con valores absurdos (high < low, negativos, etc.).

Uso:
    python scripts/verify_data.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from config import CRYPTO_SYMBOLS, TIMEFRAMES
from src.data_layer.storage import load_ohlcv

# Duración esperada de una vela por timeframe, en minutos
_TF_MINUTES = {"5m": 5, "15m": 15, "1h": 60, "4h": 240}


def verify_symbol_timeframe(symbol: str, timeframe: str) -> None:
    df = load_ohlcv(symbol, timeframe)

    print(f"\n--- {symbol} [{timeframe}] ---")

    if df.empty:
        print("  Sin datos. ¿Has ejecutado fetch_data.py?")
        return

    print(f"  Velas totales: {len(df)}")
    print(f"  Rango: {df.index.min()}  →  {df.index.max()}")

    # 1. Duplicados de timestamp (no deberían existir por la PRIMARY KEY,
    #    pero se comprueba igualmente como sanity check)
    dup_count = df.index.duplicated().sum()
    print(f"  Timestamps duplicados: {dup_count}"
          f"{'  ⚠️' if dup_count else '  ✓'}")

    # 2. Huecos: diferencia entre velas consecutivas mayor a la esperada
    expected_minutes = _TF_MINUTES.get(timeframe)
    if expected_minutes:
        diffs = df.index.to_series().diff().dropna()
        expected_delta = pd.Timedelta(minutes=expected_minutes)
        gaps = diffs[diffs > expected_delta * 1.5]  # margen de tolerancia
        print(f"  Huecos detectados (> {expected_minutes}min esperados): "
              f"{len(gaps)}{'  ⚠️' if len(gaps) else '  ✓'}")
        if len(gaps) > 0:
            print(f"    Mayor hueco: {gaps.max()}")
            print(f"    Primeros 5 huecos:")
            for ts, gap in gaps.head(5).items():
                print(f"      {ts}: hueco de {gap}")

    # 3. Valores inconsistentes (high < low, precios <= 0, volumen negativo)
    bad_hl = (df["high"] < df["low"]).sum()
    bad_price = ((df[["open", "high", "low", "close"]] <= 0).any(axis=1)).sum()
    bad_volume = (df["volume"] < 0).sum()

    print(f"  Velas con high < low: {bad_hl}{'  ⚠️' if bad_hl else '  ✓'}")
    print(f"  Velas con precio <= 0: {bad_price}"
          f"{'  ⚠️' if bad_price else '  ✓'}")
    print(f"  Velas con volumen negativo: {bad_volume}"
          f"{'  ⚠️' if bad_volume else '  ✓'}")


def main():
    for symbol in CRYPTO_SYMBOLS.values():
        for tf in TIMEFRAMES:
            verify_symbol_timeframe(symbol, tf)

    print("\nVerificación completada. Revisa cualquier ⚠️ antes de seguir "
          "a la capa de indicadores/estrategias.")


if __name__ == "__main__":
    main()
