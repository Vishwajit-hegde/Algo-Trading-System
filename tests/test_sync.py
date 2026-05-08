from datetime import date

import pandas as pd

from trading_system.data.calendar import CalendarConfig
from trading_system.data.storage import DuckDBStorage, StoragePaths
from trading_system.data.sync import (
    run_bhavcopy_sync,
    run_daily_phase1_sync,
    run_date_tags_sync,
    run_vix_sync,
)


class _FakeBhavcopyClient:
    def fetch(self, trade_date: date) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": "TCS",
                    "open": 3000.0,
                    "high": 3020.0,
                    "low": 2988.0,
                    "official_close": 3010.0,
                    "volume": 120000,
                    "delivery_volume": 40000,
                }
            ]
        )


class _FakeVIXClient:
    def fetch(self, start_date: date, end_date: date) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "date": start_date,
                    "vix_open": 13.2,
                    "vix_high": 14.1,
                    "vix_low": 12.9,
                    "vix_close": 13.8,
                    "regime": "normal",
                }
            ]
        )


def test_sync_workflows(tmp_path) -> None:
    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=tmp_path / "market_data.duckdb",
            oos_data_db=tmp_path / "oos_data.duckdb",
        )
    )
    storage.init_schema()

    bhav_result = run_bhavcopy_sync(
        storage=storage,
        client=_FakeBhavcopyClient(),
        trade_date=date(2026, 1, 1),
    )
    assert bhav_result.rows_written == 1
    assert len(storage.read_daily_bhavcopy(pd.Timestamp("2026-01-01"))) == 1

    vix_result = run_vix_sync(
        storage=storage,
        client=_FakeVIXClient(),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
    )
    assert vix_result.rows_written == 1
    assert len(storage.read_india_vix()) == 1

    cfg = CalendarConfig(
        rbi_mpc_days={date(2026, 1, 1)},
        budget_days=set(),
        election_result_days=set(),
    )
    tag_result = run_date_tags_sync(
        storage=storage,
        trading_dates=[date(2026, 1, 1), date(2026, 1, 8)],
        config=cfg,
    )
    assert tag_result.rows_written == 2
    assert len(storage.read_date_tags()) == 2


def test_daily_phase1_sync(tmp_path) -> None:
    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=tmp_path / "market_data.duckdb",
            oos_data_db=tmp_path / "oos_data.duckdb",
        )
    )
    storage.init_schema()
    cfg_path = tmp_path / "event_calendar.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "rbi_mpc_days:",
                '  - "2026-01-01"',
                "budget_days:",
                "election_result_days:",
            ]
        ),
        encoding="utf-8",
    )
    summary = run_daily_phase1_sync(
        storage=storage,
        bhavcopy_client=_FakeBhavcopyClient(),
        vix_client=_FakeVIXClient(),
        trade_date=date(2026, 1, 1),
        trading_dates=[date(2026, 1, 1), date(2026, 1, 8)],
        calendar_config_path=cfg_path,
    )
    assert summary.bhavcopy_rows == 1
    assert summary.vix_rows == 1
    assert summary.date_tag_rows == 2
