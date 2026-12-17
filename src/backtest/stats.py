"""
Estadísticas de resumen sobre un BacktestResult.

Deliberadamente NO incluye ningún juicio de "esto es bueno/malo": solo
calcula números. La interpretación (¿es esto robusto o es ruido?) se
hace fuera, con más contexto (out-of-sample, número de operaciones, etc.)
"""

from typing import Dict

from src.backtest.engine import BacktestResult


def summarize(result: BacktestResult, starting_capital: float) -> Dict:
    trades = result.trades

    if not trades:
        return {
            "num_trades": 0,
            "win_rate": None,
            "avg_r_multiple": None,
            "profit_factor": None,
            "total_return_pct": None,
            "max_drawdown_pct": None,
        }

    wins = [t for t in trades if t.pnl is not None and t.pnl > 0]
    losses = [t for t in trades if t.pnl is not None and t.pnl <= 0]

    r_multiples = [t.r_multiple for t in trades if t.r_multiple is not None]
    avg_r = sum(r_multiples) / len(r_multiples) if r_multiples else None

    gross_profit = sum(t.pnl for t in wins)
    gross_loss = abs(sum(t.pnl for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else None

    final_capital = starting_capital + sum(t.pnl for t in trades)
    total_return_pct = (final_capital / starting_capital - 1) * 100

    equity = result.equity_curve.dropna()
    running_max = equity.cummax()
    drawdown = (equity - running_max) / running_max
    max_drawdown_pct = drawdown.min() * 100 if len(drawdown) else None

    return {
        "num_trades": len(trades),
        "win_rate": len(wins) / len(trades) * 100,
        "avg_r_multiple": avg_r,
        "profit_factor": profit_factor,
        "total_return_pct": total_return_pct,
        "max_drawdown_pct": max_drawdown_pct,
    }
