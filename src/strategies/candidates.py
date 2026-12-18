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


# ---- Candidatas P1-P4 y E1 (preregistro: PREREGISTRO_CANDIDATAS_2.md, 2026-12-18) ----
def w_p1(c, vol_target=0.15):
    vol = c.pct_change().rolling(30).std() * np.sqrt(252)
    return np.minimum(1, vol_target / vol).where(vol.notna())


def w_p2(c):
    ret = c / c.shift(252) - 1
    sma = c.rolling(200).mean()
    return ((ret > 0) & (c > sma)).astype(float).where(ret.notna() & sma.notna())


def w_crypto_mom(c, lookback=90, vol_target=0.40):
    ret = c / c.shift(lookback) - 1
    vol = c.pct_change().rolling(30).std() * np.sqrt(365)
    return ((ret > 0).astype(float) * np.minimum(1, vol_target / vol)).where(ret.notna() & vol.notna())


def fraction_long(close, lookbacks=(5, 10, 20, 30, 60, 90, 150, 250, 360)):
    """Ensemble tipo Zarattini: entra si el cierre es el máximo de n días; stop en el punto medio del canal (solo sube)."""
    out = pd.DataFrame(0.0, index=close.index, columns=list(lookbacks))
    v = close.values
    for n in lookbacks:
        hi = close.rolling(n).max().values; lo = close.rolling(n).min().values; mid = (hi + lo) / 2
        inpos, stop = False, np.nan; vals = np.zeros(len(v))
        for t in range(len(v)):
            if np.isnan(hi[t]):
                continue
            if not inpos:
                if v[t] >= hi[t]:
                    inpos, stop = True, mid[t]
            else:
                stop = max(stop, mid[t])
                if v[t] < stop:
                    inpos = False
            vals[t] = 1.0 if inpos else 0.0
        out[n] = vals
    return out.mean(axis=1)


def w_e1(c, vol_target=0.25):
    f = fraction_long(c)
    vol = c.pct_change().rolling(30).std() * np.sqrt(252)
    first = c.index[359] if len(c) > 359 else c.index[-1]
    return (f * np.minimum(1, vol_target / vol)).where(vol.notna() & (c.index >= first))


# Resultado histórico de P1-P4 y E1 (scripts/run_candidates_study2.py, 2026-12-18)
HIST.update({
 "P1": {
  "fallos": 1,
  "pasa": False,
  "cagr_pct": 9.5,
  "maxdd_pct": -56.7,
  "sharpe": 0.74,
  "bh_cagr_pct": 10.3,
  "bh_maxdd_pct": -77.9,
  "bh_sharpe": 0.58
 },
 "P2": {
  "fallos": 1,
  "pasa": False,
  "cagr_pct": 9.1,
  "maxdd_pct": -43.2,
  "sharpe": 0.74,
  "bh_cagr_pct": 10.2,
  "bh_maxdd_pct": -77.9,
  "bh_sharpe": 0.58
 },
 "P3": {
  "fallos": 1,
  "pasa": False,
  "cagr_pct": 20.0,
  "maxdd_pct": -48.3,
  "sharpe": 0.73,
  "bh_cagr_pct": 23.8,
  "bh_maxdd_pct": -83.2,
  "bh_sharpe": 0.66
 },
 "P4": {
  "fallos": 1,
  "pasa": False,
  "cagr_pct": 22.1,
  "maxdd_pct": -48.2,
  "sharpe": 0.78,
  "bh_cagr_pct": 17.4,
  "bh_maxdd_pct": -94.0,
  "bh_sharpe": 0.62
 },
 "E1": {
  "fallos": 0,
  "pasa": True,
  "cagr_pct": 8.5,
  "maxdd_pct": -24.9,
  "sharpe": 0.99,
  "bh_cagr_pct": 10.1,
  "bh_maxdd_pct": -77.9,
  "bh_sharpe": 0.57
 }
})
