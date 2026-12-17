"""
Más operaciones SIN ajustar nada: las mismas estrategias y los parámetros
congelados de BTC aplicados a otras criptomonedas que nunca se usaron para
calibrar. Criterio fijado de antemano: PF > 1,2 y >= 70 operaciones por combinación.
Uso: python scripts/run_universe_test.py --fetch SYMBOL   |   python scripts/run_universe_test.py
"""
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
config.DB_PATH = "db/universe.sqlite"
from src.data_layer import storage
from src.data_layer.binance_client import fetch_klines

SYMS = ["BNBUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "LTCUSDT"]
START = datetime(2020, 1, 1, tzinfo=timezone.utc)

if len(sys.argv) > 2 and sys.argv[1] == "--fetch":
    storage.init_db()
    s = sys.argv[2]
    k = fetch_klines(s, "1h", START, datetime.now(timezone.utc))
    print(s, storage.save_klines(s, "1h", k))
    sys.exit()

from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
tf = config.FROZEN_TREND_FOLLOWING_PARAMS["BTCUSDT"]; bo = config.FROZEN_BREAKOUT_PARAMS["BTCUSDT"]
print(f"{'Activo':<9}{'Método':<5}{'n':>5}{'Win%':>7}{'PF':>6}{'R total':>9}{'  R/op':>7}")
tot = {"TF": [], "BO": []}
for s in SYMS:
    df = add_all_indicators(storage.load_ohlcv(s, "1h")).dropna(subset=["ema_200", "adx_14"])
    for name, sig, m in (("TF", trend_following.generate_signals(df, adx_threshold=tf["adx_threshold"]), tf["atr_stop_mult"]),
                         ("BO", breakout.generate_signals(df, range_period=bo["range_period"], volume_mult=bo["volume_mult"]), bo["atr_stop_mult"])):
        t = [x for x in run_backtest(df, sig, atr_stop_mult=m, starting_capital=config.STARTING_CAPITAL).trades if x.exit_reason != "end_of_data"]
        tot[name] += t
        n = len(t); w = [x for x in t if x.pnl > 0]
        gl = -sum(x.pnl for x in t if x.pnl <= 0)
        pf = sum(x.pnl for x in w) / gl if gl else float("inf")
        r = sum(x.r_multiple for x in t)
        print(f"{s:<9}{name:<5}{n:>5}{100*len(w)/max(n,1):>6.1f}%{pf:>6.2f}{r:>+9.1f}{r/max(n,1):>+7.2f}")
for name, t in tot.items():
    n = len(t); gl = -sum(x.pnl for x in t if x.pnl <= 0)
    print(f"TOTAL {name}: n={n} PF={sum(x.pnl for x in t if x.pnl>0)/gl:.2f} R={sum(x.r_multiple for x in t):+.1f}")
