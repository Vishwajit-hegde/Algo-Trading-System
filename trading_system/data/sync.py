from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from trading_system.data.bhavcopy import NSEBhavcopyClient
from trading_system.data.calendar import CalendarConfig, build_date_tags, load_calendar_config
from trading_system.data.storage import DuckDBStorage
from trading_system.data.vix import NSEIndiaVIXClient


@dataclass(slots=True)
class SyncResult:
    rows_written: int
    source: str


@dataclass(slots=True)
class DailySyncSummary:
    bhavcopy_rows: int
    vix_rows: int
    date_tag_rows: int


def run_bhavcopy_sync(
    storage: DuckDBStorage,
    client: NSEBhavcopyClient,
    trade_date: date,
) -> SyncResult:
    df = client.fetch(trade_date)
    written = storage.write_daily_bhavcopy(df, trade_date=trade_date)
    return SyncResult(rows_written=written, source="nse_bhavcopy")


def run_vix_sync(
    storage: DuckDBStorage,
    client: NSEIndiaVIXClient,
    start_date: date,
    end_date: date,
) -> SyncResult:
    df = client.fetch(start_date=start_date, end_date=end_date)
    written = storage.write_india_vix(df)
    return SyncResult(rows_written=written, source="nse_india_vix")


def run_date_tags_sync(
    storage: DuckDBStorage,
    trading_dates: list[date],
    config: CalendarConfig,
) -> SyncResult:
    tags = build_date_tags(trading_dates, config)
    written = storage.write_date_tags(tags)
    return SyncResult(rows_written=written, source="calendar_tags")


def run_daily_phase1_sync(
    storage: DuckDBStorage,
    bhavcopy_client: NSEBhavcopyClient,
    vix_client: NSEIndiaVIXClient,
    trade_date: date,
    trading_dates: list[date],
    calendar_config_path: str | Path,
) -> DailySyncSummary:
    config: CalendarConfig = load_calendar_config(calendar_config_path)
    bhavcopy_result = run_bhavcopy_sync(storage, bhavcopy_client, trade_date)
    vix_result = run_vix_sync(storage, vix_client, trade_date, trade_date)
    tags_result = run_date_tags_sync(storage, trading_dates, config)
    return DailySyncSummary(
        bhavcopy_rows=bhavcopy_result.rows_written,
        vix_rows=vix_result.rows_written,
        date_tag_rows=tags_result.rows_written,
    )
