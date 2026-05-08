from datetime import datetime

import duckdb
import pandas as pd
import pytest

from trading_system.data.storage import DuckDBStorage, OOSAccessError, StoragePaths


def test_storage_init_write_read(tmp_path) -> None:
    paths = StoragePaths(
        market_data_db=tmp_path / "market_data.duckdb",
        oos_data_db=tmp_path / "oos_data.duckdb",
    )
    storage = DuckDBStorage(paths)
    storage.init_schema()

    df = pd.DataFrame(
        [
            {
                "symbol": "RELIANCE",
                "interval": "5min",
                "ts": datetime(2026, 1, 1, 9, 15),
                "date": datetime(2026, 1, 1).date(),
                "time": datetime(2026, 1, 1, 9, 15).time(),
                "open": 100.0,
                "high": 101.0,
                "low": 99.5,
                "close": 100.5,
                "volume": 1000,
            }
        ]
    )
    inserted = storage.write_prices(df)
    assert inserted == 1

    out = storage.read_prices("RELIANCE", "5min")
    assert len(out) == 1
    assert out.iloc[0]["close"] == 100.5


def test_oos_read_requires_explicit_confirm(tmp_path) -> None:
    paths = StoragePaths(
        market_data_db=tmp_path / "market_data.duckdb",
        oos_data_db=tmp_path / "oos_data.duckdb",
    )
    with duckdb.connect(str(paths.oos_data_db)) as con:
        con.execute("CREATE TABLE sample_table AS SELECT 1 AS value")

    storage = DuckDBStorage(paths)

    with pytest.raises(OOSAccessError):
        storage.read_oos_table("sample_table")

    out = storage.read_oos_table("sample_table", explicit_confirm=True)
    assert out.iloc[0]["value"] == 1


def test_write_read_daily_bhavcopy(tmp_path) -> None:
    paths = StoragePaths(
        market_data_db=tmp_path / "market_data.duckdb",
        oos_data_db=tmp_path / "oos_data.duckdb",
    )
    storage = DuckDBStorage(paths)
    storage.init_schema()

    bhav = pd.DataFrame(
        [
            {
                "symbol": "INFY",
                "open": 1500.0,
                "high": 1512.0,
                "low": 1490.0,
                "official_close": 1508.0,
                "volume": 100000,
                "delivery_volume": 35000,
            }
        ]
    )
    written = storage.write_daily_bhavcopy(bhav, trade_date=pd.Timestamp("2026-01-01"))
    assert written == 1
    out = storage.read_daily_bhavcopy(pd.Timestamp("2026-01-01"))
    assert len(out) == 1
    assert out.iloc[0]["symbol"] == "INFY"


def test_write_read_india_vix_and_date_tags(tmp_path) -> None:
    paths = StoragePaths(
        market_data_db=tmp_path / "market_data.duckdb",
        oos_data_db=tmp_path / "oos_data.duckdb",
    )
    storage = DuckDBStorage(paths)
    storage.init_schema()

    vix_df = pd.DataFrame(
        [
            {
                "date": "2026-01-01",
                "vix_open": 14.0,
                "vix_high": 15.0,
                "vix_low": 13.5,
                "vix_close": 14.5,
                "regime": "normal",
            }
        ]
    )
    assert storage.write_india_vix(vix_df) == 1
    vix_out = storage.read_india_vix()
    assert len(vix_out) == 1
    assert vix_out.iloc[0]["regime"] == "normal"

    tags_df = pd.DataFrame(
        [
            {
                "date": "2026-01-01",
                "is_trading_day": True,
                "is_fo_weekly_expiry": False,
                "is_fo_monthly_expiry": False,
                "is_rbi_mpc_day": False,
                "is_budget_day": False,
                "is_election_result_day": False,
                "market_regime": "normal",
            }
        ]
    )
    assert storage.write_date_tags(tags_df) == 1
    tags_out = storage.read_date_tags()
    assert len(tags_out) == 1
    assert tags_out.iloc[0]["market_regime"] == "normal"
