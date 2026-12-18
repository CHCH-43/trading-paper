import sys
sys.path.insert(0,'.')
exec(open('scripts/run_daily_ensemble_study.py').read().split("# ---- comparación con nuestra cartera")[0].replace('print(','(lambda *a,**k:None)('))
# --- nuestra cartera con valoración diaria a mercado ---
src2 = open('scripts/run_portfolio_sim.py').read().split("def collect")[0]
exec(src2)
bo=config.FROZEN_BREAKOUT_PARAMS; tf=config.FROZEN_TREND_FOLLOWING_PARAMS
H={}; T=[]
for s in SYMS:
    df=add_all_indicators(load(s)).dropna(subset=["ema_200","adx_14"]); H[s]=df["close"]
    tp=tf.get(s,tf["BTCUSDT"]); bp=bo.get(s,bo["BTCUSDT"])
    for nm,sig,m in (("TF",trend_following.generate_signals(df,adx_threshold=tp["adx_threshold"]),tp["atr_stop_mult"]),
                     ("BO",breakout.generate_signals(df,range_period=bp["range_period"],volume_mult=bp["volume_mult"]),bp["atr_stop_mult"])):
        for t in run_backtest(df,sig,atr_stop_mult=m,starting_capital=config.STARTING_CAPITAL).trades:
            if t.exit_reason=="end_of_data" or t.entry_time<START: continue
            T.append(dict(entry=t.entry_time,exit=t.exit_time,sym=s,strat=nm,r=t.r_multiple,ep=t.entry_price,stop=t.stop_price))
T.sort(key=lambda x:(x["entry"],x["strat"]))
RISK=0.005; ev=[]
for i,t in enumerate(T): ev+=[(t["entry"],1,i),(t["exit"],0,i)]
ev.sort(key=lambda e:(e[0],e[1],T[e[2]]["strat"]))
cap=1.0; capat={}; pos=[]; acc=[]; realized=[]
for ts,k,i in ev:
    t=T[i]
    if k==0:
        if i in capat: cap+=RISK*capat[i]*t["r"]; pos=[j for j in pos if j!=i]; realized.append((ts,cap))
    else:
        if len(pos)<6 and all(T[j]["sym"]!=t["sym"] for j in pos): capat[i]=cap; pos.append(i); acc.append(i)
rz=pd.Series(dict(realized)); days=pd.date_range(START,pd.Timestamp("2026-12-17",tz="UTC"),freq="D")
rzd=rz.resample("1D").last().ffill().reindex(days,method="ffill").fillna(1.0)
daily_close={s:H[s].resample("1D").last().ffill() for s in SYMS}
mtm=pd.Series(0.0,index=days)
for i in acc:
    t=T[i]; c=daily_close[t["sym"]]
    for d in days[(days>=t["entry"].normalize())&(days<t["exit"].normalize())]:
        px_=c.get(d); 
        if px_ is None or np.isnan(px_): continue
        mtm[d]+=RISK*capat[i]*((px_-t["ep"])/(t["ep"]-t["stop"]) - 0.003*t["ep"]/(t["ep"]-t["stop"]))
eqo=rzd+mtm; ours=eqo.pct_change().fillna(0)
common=ours.index.intersection(net2.index); o=ours.loc[common]; z60=net2.loc[common]; z25=net.loc[common]
def m(r,name):
    yrs=len(r)/365.25; tot=(1+r).prod(); ann=tot**(1/yrs)-1; vol=r.std()*np.sqrt(365); e=(1+r).cumprod(); dd=(e/e.cummax()-1).min()
    print(f"{name:<36} anual {ann*100:6.1f}% vol {vol*100:5.1f}% Sharpe {ann/vol:5.2f} caída máx {dd*100:6.1f}% ratio {ann/abs(dd):5.2f}")
print("Valoración DIARIA a mercado, 2020-2026:")
m(o,"Nuestra cartera (a mercado)"); m(z60,"Réplica vol 60%"); m(z25,"Réplica vol 25%")
print("Correlación diaria nuestra vs réplica: %.2f | semanal: %.2f"%(o.corr(z60), o.resample("W").apply(lambda x:(1+x).prod()-1).corr(z60.resample("W").apply(lambda x:(1+x).prod()-1))))
print("\nMezclas:")
for w in (0.5,):
    m(w*o+(1-w)*z60,"50% nuestra + 50% réplica60")
m(0.5*o+0.5*z25,"50% nuestra + 50% réplica25")
m(0.75*o+0.25*z60,"75/25 (informativo)")
print("\nPor año:")
for nm,r in (("nuestra",o),("réplica60",z60),("mezcla50/50",0.5*o+0.5*z60)):
    print(f"  {nm:<12}",((1+r).groupby(r.index.year).prod()-1).mul(100).round(1).to_dict())
a=pd.Timestamp("2026-09-16",tz="UTC")
for nm,r in (("nuestra",o),("réplica60",z60),("mezcla",0.5*o+0.5*z60)): print(f"desde 16-sep-2026 {nm}: {100*((1+r[r.index>=a]).prod()-1):+.1f}%")
# primera / segunda mitad
mid=pd.Timestamp("2023-06-01",tz="UTC")
for nm,r in (("nuestra",o),("mezcla",0.5*o+0.5*z60)):
    for lab,sl in (("2020-jun23",r[r.index<mid]),("jun23-2026",r[r.index>=mid])):
        yrs=len(sl)/365.25; tot=(1+sl).prod(); e=(1+sl).cumprod(); print(f"  {nm} {lab}: Sharpe {((tot**(1/yrs)-1)/(sl.std()*np.sqrt(365))):.2f} caída {100*(e/e.cummax()-1).min():.1f}%")
