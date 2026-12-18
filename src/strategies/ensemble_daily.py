"""
Réplica de 'Catching Crypto Trends' (Zarattini, Pagani, Barbon 2025), reglas fijadas antes de probarla:
velas diarias UTC; para cada lookback n en LOOKBACKS: entra largo si el cierre = máximo de cierres de n días;
stop trailing en el punto medio del canal (solo sube); sale al primer cierre bajo el stop.
Peso por moneda = fracción de lookbacks en largo * min(1, vol_objetivo / vol_anualizada_30d) / nº de monedas.
Sin apalancamiento ni cortos. Nada se ajusta mirando resultados.
"""
import numpy as np
import pandas as pd

LOOKBACKS = [5, 10, 20, 30, 60, 90, 150, 250, 360]
COST_PER_SIDE = 0.0015   # 0,10 % comisión + 0,05 % slippage, sobre el turnover


def fraction_long(close: pd.Series) -> pd.Series:
    out = pd.DataFrame(0.0, index=close.index, columns=LOOKBACKS)
    for n in LOOKBACKS:
        hi = close.rolling(n).max(); lo = close.rolling(n).min(); mid = (hi + lo) / 2
        inpos, stop, vals = False, np.nan, []
        for t in range(len(close)):
            if np.isnan(hi.iloc[t]):
                vals.append(0.0); continue
            if not inpos:
                if close.iloc[t] >= hi.iloc[t]:
                    inpos, stop = True, mid.iloc[t]
            else:
                stop = max(stop, mid.iloc[t])
                if close.iloc[t] < stop:
                    inpos = False
            vals.append(1.0 if inpos else 0.0)
        out[n] = vals
    return out.mean(axis=1)


def target_weights(prices: pd.DataFrame, vol_target: float) -> pd.DataFrame:
    n_assets = prices.shape[1]
    W = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    for s in prices.columns:
        c = prices[s].dropna()
        f = fraction_long(c)
        vol = c.pct_change().rolling(30).std() * np.sqrt(365)
        W.loc[c.index, s] = (f * np.minimum(1, vol_target / vol).fillna(0)) / n_assets
    return W


def net_returns(prices: pd.DataFrame, W: pd.DataFrame) -> pd.Series:
    R = prices.pct_change().fillna(0)
    gross = (W.shift(1).fillna(0) * R).sum(axis=1)
    turnover = W.diff().abs().shift(1).fillna(0).sum(axis=1)
    return gross - turnover * COST_PER_SIDE
