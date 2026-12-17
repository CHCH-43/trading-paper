"""
Estrategia Trend Following: cruce EMA20/EMA50 + filtro de fuerza de
tendencia (ADX).

Este módulo SOLO decide cuándo se genera una señal de entrada. La
gestión de la salida (stop inicial y trailing por ATR) vive en el motor
de backtesting (src/backtest/engine.py), no aquí — mantener separadas
"cuándo entrar" de "cómo gestionar la posición" es lo que permite
probar la misma lógica de salida con distintas estrategias de entrada.
"""

import pandas as pd


def generate_signals(
    df: pd.DataFrame,
    adx_threshold: float = 25.0,
    require_above_ema200: bool = False,
) -> pd.Series:
    """
    df debe incluir ya las columnas de indicadores (ema_20, ema_50,
    adx_14, y ema_200 si se usa el filtro), calculadas con
    src.indicators.indicators.add_all_indicators.

    Señal de entrada larga en la vela t: EMA20 cruza por ENCIMA de EMA50
    justo en el cierre de la vela t (no estaba por encima en t-1, sí en
    t), y ADX14 en t > adx_threshold.

    require_above_ema200: si es True, añade la condición de que el
    cierre de la vela t esté por encima de la EMA200 en t (operar solo
    a favor de la tendencia de fondo). False por defecto, para mantener
    compatibilidad con la definición original ya calibrada.

    Devuelve una Series booleana alineada con df.index. La señal en la
    vela t solo usa datos disponibles hasta el cierre de t — el motor de
    backtesting es responsable de ejecutar la orden en la apertura de
    t+1, nunca en el propio cierre de t (evita look-ahead bias).
    """
    ema_fast = df["ema_20"]
    ema_slow = df["ema_50"]

    crossed_above = (ema_fast > ema_slow) & (ema_fast.shift(1) <= ema_slow.shift(1))
    adx_ok = df["adx_14"] > adx_threshold

    signal = crossed_above & adx_ok

    if require_above_ema200:
        signal = signal & (df["close"] > df["ema_200"])

    return signal.fillna(False)
