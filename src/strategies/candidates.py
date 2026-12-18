"""
Bloque 4: candidatas nuevas en vigilancia (preregistro: PREREGISTRO_CANDIDATAS.md, 2026-12-18). Reglas fijas, sin ajustar.
N1 TSMOM 12m (índice) | N2 RSI(2)+SMA200 (índice) | N3 BTC SMA200 + vol 40 % | N4 ETH igual que N3.
"""
import numpy as np
import pandas as pd

COST_IDX = 0.0005
COST_CRYPTO = 0.0015


def w_n1(c):
    ret = c / c.shift(252) - 1
    return (ret > 0).astype(float).where(ret.notna())


def rsi_wilder(c, n=2):
    d = c.diff()
    g = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + g / l.replace(0, np.nan))


def w_n2(c):
    sma200, sma5, rsi = c.rolling(200).mean(), c.rolling(5).mean(), rsi_wilder(c, 2)
    w = pd.Series(np.nan, index=c.index); inpos = False
    for t in range(200, len(c)):
        if not inpos:
            if c.iloc[t] > sma200.iloc[t] and rsi.iloc[t] < 10:
                inpos = True
        elif c.iloc[t] > sma5.iloc[t]:
            inpos = False
        w.iloc[t] = 1.0 if inpos else 0.0
    return w


def w_crypto(c, vol_target=0.40):
    sma = c.rolling(200).mean()
    vol = c.pct_change().rolling(30).std() * np.sqrt(365)
    return ((c > sma).astype(float) * np.minimum(1, vol_target / vol)).where(vol.notna() & sma.notna())


def net_returns(c, w, cost):
    w = w.fillna(0)
    r = c.pct_change().fillna(0)
    return w.shift(1).fillna(0) * r - w.diff().abs().shift(1).fillna(0) * cost


# Resultado histórico fijado el 2026-12-18 (scripts/run_candidates_study.py). N1/N2: Nasdaq Composite 1971-2026; N3/N4: Binance diario 2017-2026.
HIST = {
 "N1": {
  "fallos": 1,
  "pasa": False,
  "cagr_pct": 9.1,
  "maxdd_pct": -42.3,
  "sharpe": 0.65,
  "bh_cagr_pct": 10.2,
  "bh_maxdd_pct": -77.9,
  "bh_sharpe": 0.58
 },
 "N2": {
  "fallos": 4,
  "pasa": False,
  "cagr_pct": -0.1,
  "maxdd_pct": -76.9,
  "sharpe": 0.02,
  "bh_cagr_pct": 10.4,
  "bh_maxdd_pct": -77.9,
  "bh_sharpe": 0.59
 },
 "N3": {
  "fallos": 1,
  "pasa": False,
  "cagr_pct": 21.8,
  "maxdd_pct": -45.1,
  "sharpe": 0.81,
  "bh_cagr_pct": 17.0,
  "bh_maxdd_pct": -76.6,
  "bh_sharpe": 0.57
 },
 "N4": {
  "fallos": 0,
  "pasa": True,
  "cagr_pct": 25.6,
  "maxdd_pct": -37.7,
  "sharpe": 0.89,
  "bh_cagr_pct": 6.1,
  "bh_maxdd_pct": -90.3,
  "bh_sharpe": 0.49
 }
}
