from datetime import datetime

import pandas as pd

from trading_system.validation import (
    Trade,
    compute_benchmark_metrics,
    compute_mae_mfe,
    compute_slippage_budget,
    permutation_test_intraday,
    walk_forward_with_day_split,
)


def test_compute_mae_mfe_long_and_short() -> None:
    idx = pd.date_range("2026-01-01 09:15:00", periods=10, freq="min")
    prices = pd.DataFrame(
        {
            "high": [101.0, 101.5, 102.0, 102.5, 101.8, 101.2, 100.8, 101.0, 100.9, 101.4],
            "low": [99.5, 99.4, 99.9, 100.1, 99.7, 99.3, 99.0, 99.2, 99.1, 99.4],
        },
        index=idx,
    )
    trades = [
        Trade(
            entry_time=idx[0],
            exit_time=idx[4],
            direction="LONG",
            entry_price=100.0,
            exit_price=101.5,
            pnl_pct=0.015,
        ),
        Trade(
            entry_time=idx[5],
            exit_time=idx[9],
            direction="SHORT",
            entry_price=101.2,
            exit_price=99.6,
            pnl_pct=0.0158,
        ),
    ]

    result = compute_mae_mfe(trades, prices)

    assert result.mae_p50 > 0
    assert result.mfe_p50 > 0
    assert trades[0].mae is not None
    assert trades[1].mfe is not None


def test_compute_benchmark_metrics() -> None:
    strategy = pd.Series([0.01, -0.005, 0.007, 0.002, 0.004])
    benchmark = pd.Series([0.008, -0.004, 0.005, 0.001, 0.002])

    metrics = compute_benchmark_metrics(strategy, benchmark, periods_per_year=252)

    assert metrics.alpha > 0
    assert metrics.information_ratio > 0
    assert 0 <= metrics.pct_days_outperforming <= 1


def test_compute_slippage_budget() -> None:
    now = datetime(2026, 1, 1, 9, 15)
    trades = [
        Trade(now, now, "LONG", 100.0, 100.5, 0.005),
        Trade(now, now, "SHORT", 100.0, 99.4, 0.006),
        Trade(now, now, "LONG", 100.0, 100.3, 0.003),
    ]
    budget = compute_slippage_budget(trades, round_trip_cost_pct=0.0007, cost_cover_multiple=2.0)
    assert budget > 0


def test_permutation_test_intraday_runs() -> None:
    rows = []
    for d in pd.date_range("2026-01-01", periods=10, freq="D"):
        for t in pd.date_range("09:15:00", "10:00:00", freq="15min").time:
            rows.append({"date": d, "time": t, "ret": 0.001 if d.day % 2 == 0 else -0.001})
    data = pd.DataFrame(rows)

    def strategy_runner(frame: pd.DataFrame) -> float:
        return float(frame["ret"].mean())

    result = permutation_test_intraday(strategy_runner, data, n_permutations=100, random_state=42)

    assert len(result.null_distribution) == 100
    assert 0 <= result.p_value <= 1


def test_walk_forward_with_day_split() -> None:
    dates = pd.date_range("2024-01-01", "2025-12-31", freq="D")
    data = pd.DataFrame(
        {
            "date": dates,
            "is_fo_expiry": dates.weekday == 3,
            "ret": 0.001,
        }
    )

    def strategy_runner(frame: pd.DataFrame) -> float:
        return float(frame["ret"].mean()) if not frame.empty else 0.0

    report = walk_forward_with_day_split(
        strategy_runner,
        data,
        train_months=12,
        test_months=3,
        step_months=1,
    )

    assert len(report.windows) > 0
    assert report.windows[0].overall > 0
