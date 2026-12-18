"""
Bloque 3: tendencia en índice (Nasdaq Composite). Reglas congeladas el 2026-12-18 (ver PREREGISTRO_INDICES.md).
A  filtro SMA200: 100 % si cierre > media simple 200 días, si no 0 %.
B  gradual: fracción de {SMA50, SMA100, SMA200} que el cierre supera.
C  A x min(1, 12 % / volatilidad anualizada 30 días)  <- candidata principal.
Sin apalancamiento ni cortos. Señal al cierre t, peso aplicado al retorno de t+1. Coste 0,05 % por lado sobre el turnover. Efectivo rinde 0 %.
"""
import numpy as np
import pandas as pd

COST = 0.0005
VOL_TARGET = 0.12


def w_A(c):
    m = c.rolling(200).mean()
    return (c > m).astype(float).where(m.notna())


def w_B(c):
    ms = [c.rolling(n).mean() for n in (50, 100, 200)]
    return (sum((c > m).astype(float) for m in ms) / 3).where(ms[2].notna())


def w_C(c):
    vol = c.pct_change().rolling(30).std() * np.sqrt(252)
    return (w_A(c) * np.minimum(1, VOL_TARGET / vol)).where(vol.notna())


def net_returns(c, w):
    w = w.fillna(0)
    r = c.pct_change().fillna(0)
    return w.shift(1).fillna(0) * r - w.diff().abs().shift(1).fillna(0) * COST
