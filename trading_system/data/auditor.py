from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import pandas as pd

from trading_system.data.fetcher import normalize_smartapi_interval
from trading_system.models import QualityReport

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)
EXPECTED_5MIN_BARS_PER_SESSION = 75
CORPORATE_ACTION_JUMP_THRESHOLD = 0.25
EXPECTED_BARS_PER_SESSION: dict[str, int] = {
    "ONE_MINUTE": 375,
    "THREE_MINUTE": 125,
    "FIVE_MINUTE": 75,
    "TEN_MINUTE": 38,
    "FIFTEEN_MINUTE": 25,
    "THIRTY_MINUTE": 13,
    "ONE_HOUR": 7,
    "ONE_DAY": 1,
}


@dataclass(slots=True)
class BhavcopySnapshot:
    symbol: str
    date: pd.Timestamp
    official_close: float


class DataQualityAuditor:
    def audit(
        self,
        df: pd.DataFrame,
        symbol: str,
        interval: str = "5min",
        bhavcopy: pd.DataFrame | None = None,
    ) -> QualityReport:
        required = {"ts", "open", "high", "low", "close", "volume"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")

        frame = df.copy()
        frame["ts"] = pd.to_datetime(frame["ts"])
        frame = frame.sort_values("ts").reset_index(drop=True)

        outside_hours_ok = self._check_hours(frame)
        jump_details = self._check_corp_action_jumps(frame)
        circuit_flags = self._flag_circuit_candles(frame)
        completeness = self._check_session_completeness(frame, interval=interval)
        no_flat_runs = self._check_flat_runs(frame)
        zero_volume_pct = self._check_zero_volume(frame)
        bhavcopy_match = self._reconcile_with_bhavcopy(frame, symbol, bhavcopy)

        checks = {
            "no_outside_hours_bars": outside_hours_ok,
            "no_unadjusted_corp_actions": len(jump_details) == 0,
            "unadjusted_jump_dates": jump_details,
            "circuit_candles_flagged": circuit_flags,
            "session_completeness_pct": completeness,
            "no_flat_runs": no_flat_runs,
            "zero_volume_bars_pct": zero_volume_pct,
            "bhavcopy_close_match": bhavcopy_match,
        }

        exclusion_reasons: list[str] = []
        if completeness < 95.0:
            exclusion_reasons.append("session_completeness_below_95")
        if len(jump_details) > 0:
            exclusion_reasons.append("possible_unadjusted_corporate_action")

        return QualityReport(
            symbol=symbol,
            checks=checks,
            session_completeness_pct=completeness,
            has_unadjusted_jump=len(jump_details) > 0,
            excluded=len(exclusion_reasons) > 0,
            exclusion_reasons=exclusion_reasons,
        )

    def _check_hours(self, df: pd.DataFrame) -> bool:
        times = df["ts"].dt.time
        return bool(((times >= MARKET_OPEN) & (times <= MARKET_CLOSE)).all())

    def _check_corp_action_jumps(
        self,
        df: pd.DataFrame,
        threshold: float = CORPORATE_ACTION_JUMP_THRESHOLD,
    ) -> list[str]:
        day_close = df.groupby(df["ts"].dt.date)["close"].last()
        day_open = df.groupby(df["ts"].dt.date)["open"].first()

        jump_dates: list[str] = []
        dates = list(day_close.index)
        for idx in range(1, len(dates)):
            prev_date = dates[idx - 1]
            curr_date = dates[idx]
            prev_close = float(day_close.loc[prev_date])
            curr_open = float(day_open.loc[curr_date])
            if prev_close == 0:
                continue
            overnight_jump = abs(curr_open - prev_close) / prev_close
            if overnight_jump > threshold:
                jump_dates.append(str(curr_date))
        return jump_dates

    def _flag_circuit_candles(self, df: pd.DataFrame) -> dict[str, int]:
        spread = (df["high"] - df["low"]).abs()
        is_zero_spread = spread == 0
        flagged_count = int(is_zero_spread.sum())
        return {"flagged_count": flagged_count}

    def _check_session_completeness(self, df: pd.DataFrame, interval: str) -> float:
        per_day_counts = df.groupby(df["ts"].dt.date).size()
        if per_day_counts.empty:
            return 0.0
        api_interval = normalize_smartapi_interval(interval)
        expected = EXPECTED_BARS_PER_SESSION.get(api_interval, EXPECTED_5MIN_BARS_PER_SESSION)
        completeness = (per_day_counts / expected) * 100.0
        return float(completeness.mean())

    def _check_flat_runs(self, df: pd.DataFrame, max_allowed_run: int = 10) -> bool:
        ohlc = df[["open", "high", "low", "close"]].astype(float)
        same_as_prev = ohlc.eq(ohlc.shift()).all(axis=1)

        run = 0
        for flag in same_as_prev.fillna(False):
            if flag:
                run += 1
                if run > max_allowed_run:
                    return False
            else:
                run = 0
        return True

    def _check_zero_volume(self, df: pd.DataFrame) -> float:
        total = len(df)
        if total == 0:
            return 0.0
        zero_count = int((df["volume"] == 0).sum())
        return (zero_count / total) * 100.0

    def _reconcile_with_bhavcopy(
        self,
        df: pd.DataFrame,
        symbol: str,
        bhavcopy: pd.DataFrame | None,
        tolerance: float = 0.005,
    ) -> bool | None:
        if bhavcopy is None or bhavcopy.empty:
            return None

        expected_cols = {"symbol", "date", "official_close"}
        if not expected_cols.issubset(bhavcopy.columns):
            raise ValueError(f"Bhavcopy must contain {sorted(expected_cols)}")

        intraday_close = (
            df.groupby(df["ts"].dt.date)["close"].last().rename_axis("date").reset_index()
        )
        intraday_close["date"] = pd.to_datetime(intraday_close["date"]).dt.normalize()

        bhav = bhavcopy.copy()
        bhav = bhav[bhav["symbol"] == symbol]
        bhav["date"] = pd.to_datetime(bhav["date"]).dt.normalize()

        merged = intraday_close.merge(
            bhav[["date", "official_close"]],
            on="date",
            how="inner",
        )
        if merged.empty:
            return None

        rel_diff = (merged["close"] - merged["official_close"]).abs() / merged["official_close"]
        return bool((rel_diff <= tolerance).all())
