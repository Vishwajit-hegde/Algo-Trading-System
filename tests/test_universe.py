from datetime import date

import pandas as pd

from trading_system.data.universe import UniverseFilters, filter_nifty500_universe


def test_filter_nifty500_universe_applies_constraints() -> None:
    df = pd.DataFrame(
        [
            {
                "symbol": "AAA",
                "avg_daily_value_inr": 20_00_00_000,
                "listing_date": date(2010, 1, 1),
                "last_close": 250.0,
                "under_surveillance": False,
                "asm_flag": False,
                "gsm_flag": False,
            },
            {
                "symbol": "BBB",
                "avg_daily_value_inr": 5_00_00_000,  # too low
                "listing_date": date(2010, 1, 1),
                "last_close": 300.0,
                "under_surveillance": False,
                "asm_flag": False,
                "gsm_flag": False,
            },
            {
                "symbol": "CCC",
                "avg_daily_value_inr": 20_00_00_000,
                "listing_date": date(2025, 1, 1),  # too new
                "last_close": 300.0,
                "under_surveillance": False,
                "asm_flag": False,
                "gsm_flag": False,
            },
            {
                "symbol": "DDD",
                "avg_daily_value_inr": 20_00_00_000,
                "listing_date": date(2010, 1, 1),
                "last_close": 20.0,  # too cheap
                "under_surveillance": False,
                "asm_flag": False,
                "gsm_flag": False,
            },
            {
                "symbol": "EEE",
                "avg_daily_value_inr": 20_00_00_000,
                "listing_date": date(2010, 1, 1),
                "last_close": 300.0,
                "under_surveillance": True,  # excluded
                "asm_flag": False,
                "gsm_flag": False,
            },
        ]
    )
    filters = UniverseFilters(
        min_avg_daily_value_inr=10_00_00_000,
        min_listing_years=3,
        price_min=50,
    )

    out = filter_nifty500_universe(df, as_of_date=pd.Timestamp("2026-01-01"), filters=filters)
    assert list(out["symbol"]) == ["AAA"]
