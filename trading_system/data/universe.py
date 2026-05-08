from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(slots=True)
class UniverseFilters:
    min_avg_daily_value_inr: float
    min_listing_years: int
    price_min: float
    exclude_under_surveillance: bool = True
    exclude_asm_gsm_stocks: bool = True


def filter_nifty500_universe(
    universe_df: pd.DataFrame,
    as_of_date: pd.Timestamp,
    filters: UniverseFilters,
) -> pd.DataFrame:
    required = {
        "symbol",
        "avg_daily_value_inr",
        "listing_date",
        "last_close",
        "under_surveillance",
        "asm_flag",
        "gsm_flag",
    }
    missing = required - set(universe_df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    df = universe_df.copy()
    df["listing_date"] = pd.to_datetime(df["listing_date"])
    as_of = pd.Timestamp(as_of_date).normalize()

    listing_years = (as_of - df["listing_date"]).dt.days / 365.25
    mask = (
        (df["avg_daily_value_inr"] >= filters.min_avg_daily_value_inr)
        & (listing_years >= filters.min_listing_years)
        & (df["last_close"] >= filters.price_min)
    )

    if filters.exclude_under_surveillance:
        mask &= ~df["under_surveillance"].astype(bool)
    if filters.exclude_asm_gsm_stocks:
        mask &= ~(df["asm_flag"].astype(bool) | df["gsm_flag"].astype(bool))

    out = df.loc[mask].sort_values("avg_daily_value_inr", ascending=False).reset_index(drop=True)
    return out
