"""
Indicadores técnicos.

Principio de diseño: cada función es pura (recibe un DataFrame OHLCV,
devuelve una Series o DataFrame nuevo) y no modifica el original.
Todos los cálculos son causales (solo usan datos hasta la vela actual);
el cuidado de no usar el valor de la vela actual en la señal de trading
(evitar look-ahead) se hace en la capa de estrategias, no aquí.

Se espera que el DataFrame de entrada tenga como mínimo las columnas:
open, high, low, close, volume
"""

import pandas as pd
import numpy as np


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(window=period).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    result = 100 - (100 / (1 + rs))
    # Cuando avg_loss es 0 (solo subidas), RSI = 100 por definición
    result = result.fillna(100)
    return result


def macd(
    series: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> pd.DataFrame:
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, signal)
    histogram = macd_line - signal_line

    return pd.DataFrame({
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
    })


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)

    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)

    return tr.ewm(alpha=1 / period, adjust=False).mean()


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr_series = atr(df, period=1)  # true range sin suavizar todavía
    atr_smooth = tr_series.ewm(alpha=1 / period, adjust=False).mean()

    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(
        alpha=1 / period, adjust=False
    ).mean() / atr_smooth.replace(0, np.nan)

    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(
        alpha=1 / period, adjust=False
    ).mean() / atr_smooth.replace(0, np.nan)

    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_value = dx.ewm(alpha=1 / period, adjust=False).mean()

    return adx_value.fillna(0)


def volume_sma(df: pd.DataFrame, period: int = 20) -> pd.Series:
    return sma(df["volume"], period)


def rolling_vwap(df: pd.DataFrame, window: int = 20) -> pd.Series:
    """
    VWAP aproximado sobre una ventana móvil (no de sesión, porque cripto
    cotiza 24/7 y no hay "apertura de sesión" natural como en índices).

    IMPORTANTE: esto es una aproximación razonable para fase 1, no el
    VWAP de sesión estándar que se usa en mercados con horario definido.
    Cuando incorporemos índices habrá que revisar este cálculo.
    """
    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    pv = typical_price * df["volume"]

    cum_pv = pv.rolling(window=window).sum()
    cum_vol = df["volume"].rolling(window=window).sum()

    return cum_pv / cum_vol.replace(0, np.nan)


def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Conveniencia: añade el set de indicadores acordado en el diseño
    (EMA 20/50/200, RSI, MACD, ATR, ADX, volumen, VWAP) al DataFrame.
    No añade nada que no esté en la lista original a propósito —
    cada indicador debe justificar su presencia en una estrategia.
    """
    out = df.copy()

    out["ema_20"] = ema(out["close"], 20)
    out["ema_50"] = ema(out["close"], 50)
    out["ema_200"] = ema(out["close"], 200)

    out["rsi_14"] = rsi(out["close"], 14)

    macd_df = macd(out["close"])
    out["macd"] = macd_df["macd"]
    out["macd_signal"] = macd_df["signal"]
    out["macd_hist"] = macd_df["histogram"]

    out["atr_14"] = atr(out, 14)
    out["adx_14"] = adx(out, 14)

    out["volume_sma_20"] = volume_sma(out, 20)
    out["vwap_20"] = rolling_vwap(out, 20)

    return out
