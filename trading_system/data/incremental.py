from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from trading_system.data.fetcher import normalize_smartapi_interval


def interval_step(interval: str) -> timedelta:
    api_interval = normalize_smartapi_interval(interval)
    if api_interval == "ONE_MINUTE":
        return timedelta(minutes=1)
    if api_interval == "THREE_MINUTE":
        return timedelta(minutes=3)
    if api_interval == "FIVE_MINUTE":
        return timedelta(minutes=5)
    if api_interval == "TEN_MINUTE":
        return timedelta(minutes=10)
    if api_interval == "FIFTEEN_MINUTE":
        return timedelta(minutes=15)
    if api_interval == "THIRTY_MINUTE":
        return timedelta(minutes=30)
    if api_interval == "ONE_HOUR":
        return timedelta(hours=1)
    if api_interval == "ONE_DAY":
        return timedelta(days=1)
    raise ValueError(f"Unsupported interval: {interval}")


def compute_fetch_window(
    min_existing: pd.Timestamp | None,
    max_existing: pd.Timestamp | None,
    from_dt: datetime,
    to_dt: datetime,
    interval: str,
) -> tuple[datetime | None, datetime | None, str]:
    if min_existing is None or max_existing is None:
        return from_dt, to_dt, "full_fetch"

    min_dt = pd.Timestamp(min_existing).to_pydatetime()
    max_dt = pd.Timestamp(max_existing).to_pydatetime()
    step = interval_step(interval)

    if min_dt <= from_dt and max_dt >= to_dt:
        return None, None, "already_ingested"

    if min_dt <= from_dt and max_dt < to_dt:
        start = max_dt + step
        if start > to_dt:
            return None, None, "already_ingested"
        return start, to_dt, "tail_only"

    if min_dt > from_dt and max_dt >= to_dt:
        end = min_dt - step
        if end < from_dt:
            return None, None, "already_ingested"
        return from_dt, end, "head_only"

    # Existing data is partial/mid-window: safest option is full request.
    return from_dt, to_dt, "full_fetch"
