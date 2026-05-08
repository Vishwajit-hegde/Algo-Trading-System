from datetime import datetime, timedelta

import pandas as pd

from trading_system.data.auditor import DataQualityAuditor
from trading_system.data.pipeline import IngestionRequest, run_symbol_ingestion
from trading_system.data.storage import DuckDBStorage, StoragePaths


def _make_day(day: datetime, start_price: float, bars: int = 75) -> pd.DataFrame:
    rows = []
    ts = datetime(day.year, day.month, day.day, 9, 15)
    price = start_price
    for _ in range(bars):
        rows.append(
            {
                "ts": ts,
                "open": price,
                "high": price + 0.4,
                "low": price - 0.4,
                "close": price + 0.1,
                "volume": 1000,
            }
        )
        price += 0.1
        ts += timedelta(minutes=5)
    return pd.DataFrame(rows)


class _PassFetcher:
    def get_historical_candles(self, **kwargs):
        d1 = _make_day(datetime(2026, 1, 1), 100.0)
        d2 = _make_day(datetime(2026, 1, 2), 108.0)
        return pd.concat([d1, d2], ignore_index=True)


class _FailFetcher:
    def get_historical_candles(self, **kwargs):
        d1 = _make_day(datetime(2026, 1, 1), 100.0)
        d2 = _make_day(datetime(2026, 1, 2), 145.0)
        return pd.concat([d1, d2], ignore_index=True)


def test_run_symbol_ingestion_writes_data(tmp_path) -> None:
    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=tmp_path / "market_data.duckdb",
            oos_data_db=tmp_path / "oos_data.duckdb",
        )
    )
    storage.init_schema()
    req = IngestionRequest(
        symbol="RELIANCE",
        symboltoken="1234",
        exchange="NSE",
        interval="5min",
        from_dt=datetime(2026, 1, 1, 9, 15),
        to_dt=datetime(2026, 1, 2, 15, 30),
    )
    res = run_symbol_ingestion(
        request=req,
        fetcher=_PassFetcher(),
        auditor=DataQualityAuditor(),
        storage=storage,
    )
    assert res.excluded is False
    assert res.rows_written > 0
    out = storage.read_prices("RELIANCE", "5min")
    assert len(out) == res.rows_written


def test_run_symbol_ingestion_excludes_bad_data(tmp_path) -> None:
    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=tmp_path / "market_data.duckdb",
            oos_data_db=tmp_path / "oos_data.duckdb",
        )
    )
    storage.init_schema()
    req = IngestionRequest(
        symbol="RELIANCE",
        symboltoken="1234",
        exchange="NSE",
        interval="5min",
        from_dt=datetime(2026, 1, 1, 9, 15),
        to_dt=datetime(2026, 1, 2, 15, 30),
    )
    res = run_symbol_ingestion(
        request=req,
        fetcher=_FailFetcher(),
        auditor=DataQualityAuditor(),
        storage=storage,
    )
    assert res.excluded is True
    assert "possible_unadjusted_corporate_action" in res.exclusion_reasons
    assert res.rows_written == 0
