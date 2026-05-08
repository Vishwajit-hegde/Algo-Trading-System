from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import calendar as pycalendar
from pathlib import Path

import pandas as pd
import yaml


@dataclass(slots=True)
class CalendarConfig:
    rbi_mpc_days: set[date]
    budget_days: set[date]
    election_result_days: set[date]


def _parse_date_list(items: list[str] | None) -> set[date]:
    if not items:
        return set()
    return {pd.Timestamp(x).date() for x in items}


def load_calendar_config(path: str | Path) -> CalendarConfig:
    with Path(path).open("r", encoding="utf-8") as f:
        payload = yaml.safe_load(f) or {}

    return CalendarConfig(
        rbi_mpc_days=_parse_date_list(payload.get("rbi_mpc_days")),
        budget_days=_parse_date_list(payload.get("budget_days")),
        election_result_days=_parse_date_list(payload.get("election_result_days")),
    )


def is_last_thursday(dt: date) -> bool:
    if dt.weekday() != 3:  # Thursday
        return False
    last_day = pycalendar.monthrange(dt.year, dt.month)[1]
    return dt.day + 7 > last_day


def build_date_tags(trading_dates: list[date], config: CalendarConfig) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for dt in sorted(trading_dates):
        is_weekly_expiry = dt.weekday() == 3
        is_monthly_expiry = is_last_thursday(dt)
        is_event = (
            dt in config.rbi_mpc_days
            or dt in config.budget_days
            or dt in config.election_result_days
        )
        if is_event:
            regime = "event"
        elif is_weekly_expiry:
            regime = "expiry"
        else:
            regime = "normal"

        rows.append(
            {
                "date": dt,
                "is_trading_day": True,
                "is_fo_weekly_expiry": is_weekly_expiry,
                "is_fo_monthly_expiry": is_monthly_expiry,
                "is_rbi_mpc_day": dt in config.rbi_mpc_days,
                "is_budget_day": dt in config.budget_days,
                "is_election_result_day": dt in config.election_result_days,
                "market_regime": regime,
            }
        )

    return pd.DataFrame(rows)
