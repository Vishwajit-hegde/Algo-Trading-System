from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import numpy as np
import pandas as pd

DEFAULT_ROUND_TRIP_COST_PCT = 0.0007


@dataclass(slots=True)
class Trade:
    entry_time: datetime
    exit_time: datetime
    direction: str
    entry_price: float
    exit_price: float
    pnl_pct: float
    mae: float | None = None
    mfe: float | None = None


@dataclass(slots=True)
class ValidationMetrics:
    cagr: float
    sharpe: float
    sortino: float
    max_drawdown: float
    profit_factor: float
    win_rate: float
    avg_win_loss_ratio: float
    trade_count: int
    calmar: float
    benchmark_cagr: float
    alpha: float
    information_ratio: float
    pct_windows_beat_benchmark: float
    mae_p50: float
    mae_p90: float
    mfe_p50: float
    mfe_p90: float
    mae_mfe_ratio: float
    avg_duration_minutes: float
    pct_resolved_30min: float
    pct_resolved_60min: float
    pct_resolved_90min: float
    forced_squareoff_rate: float
    max_tolerable_slippage_pct: float
    time_of_day_sharpe: dict[int, float]
    net_profit_after_costs: float
    long_sharpe: float
    short_sharpe: float
    long_win_rate: float
    short_win_rate: float


@dataclass(slots=True)
class MAEMFEResult:
    mae_p50: float
    mae_p90: float
    mfe_p50: float
    mfe_p90: float
    mae_mfe_ratio: float


@dataclass(slots=True)
class BenchmarkMetrics:
    alpha: float
    information_ratio: float
    pct_days_outperforming: float


@dataclass(slots=True)
class PermutationResult:
    real_metric: float
    null_distribution: list[float]
    p_value: float


@dataclass(slots=True)
class WalkForwardWindowResult:
    train_start: pd.Timestamp
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    overall: float
    expiry_days: float | None
    non_expiry_days: float | None


@dataclass(slots=True)
class WalkForwardReport:
    windows: list[WalkForwardWindowResult]


def compute_mae_mfe(trades: list[Trade], prices_1min: pd.DataFrame) -> MAEMFEResult:
    if not trades:
        return MAEMFEResult(0.0, 0.0, 0.0, 0.0, 0.0)
    if not {"high", "low"}.issubset(prices_1min.columns):
        raise ValueError("prices_1min must contain 'high' and 'low' columns.")
    if not isinstance(prices_1min.index, pd.DatetimeIndex):
        raise ValueError("prices_1min index must be a DatetimeIndex.")

    maes: list[float] = []
    mfes: list[float] = []

    for trade in trades:
        bars = prices_1min.loc[trade.entry_time : trade.exit_time]
        if bars.empty:
            continue
        direction = trade.direction.upper()
        if direction == "LONG":
            mae = (trade.entry_price - float(bars["low"].min())) / trade.entry_price
            mfe = (float(bars["high"].max()) - trade.entry_price) / trade.entry_price
        elif direction == "SHORT":
            mae = (float(bars["high"].max()) - trade.entry_price) / trade.entry_price
            mfe = (trade.entry_price - float(bars["low"].min())) / trade.entry_price
        else:
            raise ValueError("trade.direction must be 'LONG' or 'SHORT'.")

        trade.mae = max(mae, 0.0)
        trade.mfe = max(mfe, 0.0)
        maes.append(trade.mae)
        mfes.append(trade.mfe)

    if not maes or not mfes:
        return MAEMFEResult(0.0, 0.0, 0.0, 0.0, 0.0)

    mae_arr = np.array(maes)
    mfe_arr = np.array(mfes)
    mae_p50 = float(np.percentile(mae_arr, 50))
    mae_p90 = float(np.percentile(mae_arr, 90))
    mfe_p50 = float(np.percentile(mfe_arr, 50))
    mfe_p90 = float(np.percentile(mfe_arr, 90))
    mae_mfe_ratio = float(mfe_p50 / mae_p50) if mae_p50 > 0 else 0.0
    return MAEMFEResult(mae_p50, mae_p90, mfe_p50, mfe_p90, mae_mfe_ratio)


def compute_benchmark_metrics(
    strategy_returns: pd.Series,
    benchmark_returns: pd.Series,
    periods_per_year: int = 252,
) -> BenchmarkMetrics:
    if len(strategy_returns) == 0 or len(benchmark_returns) == 0:
        return BenchmarkMetrics(0.0, 0.0, 0.0)

    aligned = pd.concat([strategy_returns, benchmark_returns], axis=1).dropna()
    if aligned.empty:
        return BenchmarkMetrics(0.0, 0.0, 0.0)

    strategy_col = aligned.iloc[:, 0]
    benchmark_col = aligned.iloc[:, 1]
    alpha = float((strategy_col.mean() - benchmark_col.mean()) * periods_per_year)
    diff = strategy_col - benchmark_col
    tracking_error = float(diff.std(ddof=1))
    information_ratio = alpha / (tracking_error * np.sqrt(periods_per_year)) if tracking_error > 0 else 0.0
    pct_days_outperforming = float((strategy_col > benchmark_col).mean())
    return BenchmarkMetrics(alpha, information_ratio, pct_days_outperforming)


def compute_slippage_budget(
    trades: list[Trade],
    round_trip_cost_pct: float = DEFAULT_ROUND_TRIP_COST_PCT,
    cost_cover_multiple: float = 2.0,
) -> float:
    if not trades:
        return 0.0
    mean_profit = float(np.mean([t.pnl_pct for t in trades]))
    min_acceptable = round_trip_cost_pct * cost_cover_multiple
    return (mean_profit - min_acceptable) / 2.0


def permutation_test_intraday(
    strategy_runner: Callable[[pd.DataFrame], float],
    data: pd.DataFrame,
    n_permutations: int = 1000,
    random_state: int | None = None,
) -> PermutationResult:
    if n_permutations <= 0:
        raise ValueError("n_permutations must be > 0.")
    if not {"date", "time"}.issubset(data.columns):
        raise ValueError("data must contain 'date' and 'time' columns.")

    frame = data.copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame = frame.sort_values(["date", "time"]).reset_index(drop=True)

    rng = np.random.default_rng(random_state)
    unique_dates = frame["date"].drop_duplicates().to_numpy()
    real_metric = float(strategy_runner(frame))
    null_distribution: list[float] = []

    for _ in range(n_permutations):
        shuffled_dates = rng.permutation(unique_dates)
        date_map = dict(zip(unique_dates, shuffled_dates))
        permuted = frame.copy()
        permuted["date"] = permuted["date"].map(date_map)
        permuted = permuted.sort_values(["date", "time"]).reset_index(drop=True)
        null_distribution.append(float(strategy_runner(permuted)))

    p_value = float(np.mean([metric >= real_metric for metric in null_distribution]))
    return PermutationResult(real_metric, null_distribution, p_value)


def walk_forward_with_day_split(
    strategy_runner: Callable[[pd.DataFrame], float],
    data: pd.DataFrame,
    train_months: int = 12,
    test_months: int = 3,
    step_months: int = 1,
) -> WalkForwardReport:
    required = {"date", "is_fo_expiry"}
    if not required.issubset(data.columns):
        raise ValueError("data must contain 'date' and 'is_fo_expiry' columns.")
    if train_months <= 0 or test_months <= 0 or step_months <= 0:
        raise ValueError("train_months, test_months, step_months must be > 0.")

    frame = data.copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame = frame.sort_values("date").reset_index(drop=True)

    min_date = frame["date"].min()
    max_date = frame["date"].max()
    cursor = pd.Timestamp(min_date).normalize()
    windows: list[WalkForwardWindowResult] = []

    while True:
        train_start = cursor
        train_end = (train_start + pd.DateOffset(months=train_months)) - pd.Timedelta(days=1)
        test_start = train_end + pd.Timedelta(days=1)
        test_end = (test_start + pd.DateOffset(months=test_months)) - pd.Timedelta(days=1)
        if test_end > max_date:
            break

        oos = frame[(frame["date"] >= test_start) & (frame["date"] <= test_end)]
        if oos.empty:
            cursor = cursor + pd.DateOffset(months=step_months)
            continue

        expiry = oos[oos["is_fo_expiry"]]
        non_expiry = oos[~oos["is_fo_expiry"]]
        windows.append(
            WalkForwardWindowResult(
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
                overall=float(strategy_runner(oos)),
                expiry_days=float(strategy_runner(expiry)) if not expiry.empty else None,
                non_expiry_days=float(strategy_runner(non_expiry)) if not non_expiry.empty else None,
            )
        )
        cursor = cursor + pd.DateOffset(months=step_months)

    return WalkForwardReport(windows=windows)
