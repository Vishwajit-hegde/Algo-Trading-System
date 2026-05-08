from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from trading_system.data.calendar import load_calendar_config
from trading_system.data.storage import DuckDBStorage, StoragePaths
from trading_system.data.sync import run_date_tags_sync


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build and store date tags using trading dates present in prices table."
    )
    parser.add_argument("--from-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--market-db", default="data/market_data.duckdb")
    parser.add_argument("--oos-db", default="data/oos_data.duckdb")
    parser.add_argument("--calendar-config", default="config/event_calendar.yaml")
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    start = _parse_date(args.from_date).date()
    end = _parse_date(args.to_date).date()
    if start > end:
        raise ValueError("--from-date must be <= --to-date")

    market_db = Path(args.market_db)
    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=market_db,
            oos_data_db=Path(args.oos_db),
        )
    )
    storage.init_schema()

    with duckdb.connect(str(market_db)) as con:
        date_df = con.execute(
            """
            SELECT DISTINCT date
            FROM prices
            WHERE date >= ? AND date <= ?
            ORDER BY date
            """,
            [start, end],
        ).fetchdf()
    trading_dates = pd.to_datetime(date_df["date"]).dt.date.tolist() if not date_df.empty else []
    if not trading_dates:
        print("date_tags_sync: skipped (no trading dates found in prices table for range)")
        return

    config = load_calendar_config(args.calendar_config)
    result = run_date_tags_sync(storage, trading_dates=trading_dates, config=config)
    print(
        f"date_tags_sync_summary: from={args.from_date} to={args.to_date} "
        f"trading_days={len(trading_dates)} rows_written={result.rows_written}"
    )


if __name__ == "__main__":
    main()
