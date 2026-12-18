"""
PRE-REGISTRO (fijado antes de ver resultados) — réplica de 'Catching Crypto Trends' (Zarattini, Pagani, Barbon 2025), sin ajustar:
 - Velas diarias UTC. Para cada moneda y cada lookback n en {5,10,20,30,60,90,150,250,360}: se entra largo si el cierre = máximo de cierres de n días;
   stop trailing en el punto medio del canal (máx.+mín. de cierres de n días), solo sube; se sale al primer cierre bajo el stop.
 - Señal de la moneda = fracción de lookbacks en largo. Peso = fracción * min(1, 25% / vol_anualizada_30d) / 8 monedas. Sin apalancamiento, sin cortos.
 - Costes 0,10 % comisión + 0,05 % slippage por lado sobre el turnover. Ejecución al cierre diario (= apertura siguiente).
 - Universo: las mismas 8 monedas. Evaluación desde 2020-01-01. Métricas con valoración diaria a mercado.
"""
import sys
sys.path.insert(0,'.')
src = open('scripts/run_portfolio_sim.py').read().split("def collect")[0]
exec(src)
import numpy as np
SYMS=["BTCUSDT","ETHUSDT","BNBUSDT","SOLUSDT","XRPUSDT","ADAUSDT","LINKUSDT","LTCUSDT"]
LB=[5,10,20,30,60,90,150,250,360]; TV=0.25; COST=0.0015
px={}
for s in SYMS:
    d=load(s); 
    d=pd.concat([d]) 
    px[s]=d["close"].resample("1D").last().dropna()
# precargar más historia para BTC/ETH (load recorta a 2020-60d): recargar completo
for s in ["BTCUSDT","ETHUSDT"]:
    parts=[]
    for db in ("db/history_pre2023.sqlite","db/market_data.sqlite"):
        storage.DB_PATH=db; config.DB_PATH=db
        parts.append(storage.load_ohlcv(s,"1h"))
    d=pd.concat(parts); d=d[~d.index.duplicated(keep="last")].sort_index()
    px[s]=d["close"].resample("1D").last().dropna()
P=pd.DataFrame(px).sort_index()
def frac_long(c):
    out=pd.DataFrame(0.0,index=c.index,columns=LB)
    for n in LB:
        hi=c.rolling(n).max(); lo=c.rolling(n).min(); mid=(hi+lo)/2
        inpos=False; stop=np.nan; vals=[]
        for t in range(len(c)):
            if np.isnan(hi.iloc[t]): vals.append(0.0); continue
            if not inpos:
                if c.iloc[t]>=hi.iloc[t]: inpos=True; stop=mid.iloc[t]
            else:
                stop=max(stop,mid.iloc[t])
                if c.iloc[t]<stop: inpos=False
            vals.append(1.0 if inpos else 0.0)
        out[n]=vals
    return out.mean(axis=1)
W=pd.DataFrame(0.0,index=P.index,columns=SYMS)
for s in SYMS:
    c=P[s].dropna(); f=frac_long(c)
    vol=c.pct_change().rolling(30).std()*np.sqrt(365)
    W.loc[c.index,s]=(f*np.minimum(1,TV/vol).fillna(0))/len(SYMS)
R=P.pct_change().fillna(0)
w_prev=W.shift(1).fillna(0)            # peso decidido al cierre t-1 gana el retorno de t
gross=(w_prev*R).sum(axis=1)
turn=(W.diff().abs().shift(1).fillna(0)).sum(axis=1)
net=gross-turn*COST
eq=(1+net).cumprod()
start=pd.Timestamp("2020-01-01",tz="UTC")
def met(r,name):
    r=r[r.index>=start] if hasattr(r.index,'tz') else r
    yrs=len(r)/365.25*1.0
    tot=(1+r).prod(); ann=tot**(1/yrs)-1; vol=r.std()*np.sqrt(365)
    e=(1+r).cumprod(); dd=(e/e.cummax()-1).min()
    print(f"{name:<34} anual {ann*100:6.1f}% vol {vol*100:5.1f}% Sharpe {ann/vol if vol else 0:5.2f} caída máx {dd*100:6.1f}% ratio {ann/abs(dd) if dd else 0:5.2f}")
    return tot
print("Exposición media a mercado: %.0f%% | turnover diario medio %.2f%%"%(100*W.sum(axis=1)[W.index>=start].mean(),100*turn[turn.index>=start].mean()))
bh_btc=R["BTCUSDT"]; ew=(R.where(P.notna(),0)).sum(axis=1)/P.notna().sum(axis=1).clip(lower=1)
print("\nPeriodo completo 2020-2026:")
met(net,"Réplica Zarattini (25% vol)"); met(bh_btc,"Comprar y mantener BTC"); met(ew,"Comprar y mantener 8 monedas")
for nm,a,b in [("2020-2022","2020-01-01","2023-01-01"),("2023-2026","2023-01-01","2030-01-01"),("2025-2026","2025-01-01","2030-01-01")]:
    a=pd.Timestamp(a,tz="UTC");b=pd.Timestamp(b,tz="UTC")
    r=net[(net.index>=a)&(net.index<b)]; bt=bh_btc[(bh_btc.index>=a)&(bh_btc.index<b)]
    e=(1+r).cumprod(); print(f"{nm}: réplica {100*((1+r).prod()-1):+6.1f}% caída {100*(e/e.cummax()-1).min():5.1f}% | BTC {100*((1+bt).prod()-1):+6.1f}%")
f=pd.Timestamp("2026-09-16",tz="UTC"); r=net[net.index>=f]; print(f"Desde 16-sep-2026: réplica {100*((1+r).prod()-1):+.1f}% | BTC {100*((1+bh_btc[bh_btc.index>=f]).prod()-1):+.1f}%")
y=net[net.index>=start]; print("\nPor año (réplica):",((1+y).groupby(y.index.year).prod()-1).mul(100).round(1).to_dict())
# versión escalada: misma estrategia con objetivo de vol 60% (sin apalancamiento: peso total <=1)
W2=pd.DataFrame(0.0,index=P.index,columns=SYMS)
for s in SYMS:
    c=P[s].dropna(); f2=frac_long(c); vol=c.pct_change().rolling(30).std()*np.sqrt(365)
    W2.loc[c.index,s]=(f2*np.minimum(1,0.60/vol).fillna(0))/len(SYMS)
net2=(W2.shift(1).fillna(0)*R).sum(axis=1)-(W2.diff().abs().shift(1).fillna(0)).sum(axis=1)*COST
print("\nVariante informativa con objetivo de vol 60% (no preregistrada):"); met(net2,"Réplica vol 60%")

# ---- comparación con nuestra cartera actual (curva realizada, ffill diario) ----
src2 = open('scripts/run_portfolio_sim.py').read().split("trades = collect()")[0]
exec(src2)
trs = collect(); RISK=0.005
ev=[]
for tr in trs: ev += [(tr[0],1,tr),(tr[1],0,tr)]
ev.sort(key=lambda e:(e[0],e[1],e[2][3])); cap=1.0; cap_at={}; pos=[]; cur=[]
for ts,k,tr in ev:
    if k==0:
        if id(tr) in cap_at: cap+=RISK*cap_at.pop(id(tr))*tr[4]; pos=[p for p in pos if p is not tr]; cur.append((ts,cap))
    else:
        if len(pos)<6 and all(p[2]!=tr[2] for p in pos): cap_at[id(tr)]=cap; pos.append(tr)
oc=pd.Series(dict(cur)).resample("1D").last().ffill()
ours=oc.pct_change().fillna(0)
common=ours.index.intersection(net2.index)
o=ours.loc[common]; z=net2.loc[common]; z25=net.loc[common]
print("\n--- Comparación sobre el mismo periodo (curva realizada nuestra; infravalora su volatilidad) ---")
met(o,"Nuestra cartera actual"); met(z,"Réplica vol 60%"); met(z25,"Réplica vol 25%")
print("Correlación diaria nuestra vs réplica 60%%: %.2f"%o.corr(z))
met(0.5*o+0.5*z,"Mezcla 50/50 (informativo)")
for nm,a in [("2025",'2025-01-01'),("2026",'2026-01-01'),("desde 16-sep-26",'2026-09-16')]:
    a=pd.Timestamp(a,tz="UTC"); 
    print(f"{nm}: nuestra {100*((1+o[o.index>=a]).prod()-1):+.1f}% | réplica60 {100*((1+z[z.index>=a]).prod()-1):+.1f}% | réplica25 {100*((1+z25[z25.index>=a]).prod()-1):+.1f}%")
