from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from trading_system.data.bhavcopy import BhavcopyError, NSEBhavcopyClient
from trading_system.data.storage import DuckDBStorage, StoragePaths


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


def _trading_weekdays(start: date, end: date) -> list[date]:
    days: list[date] = []
    cur = start
    while cur <= end:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fetch NSE daily bhavcopy into DuckDB.")
    parser.add_argument("--from-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--market-db", default="data/market_data.duckdb")
    parser.add_argument("--oos-db", default="data/oos_data.duckdb")
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    start = _parse_date(args.from_date).date()
    end = _parse_date(args.to_date).date()
    if start > end:
        raise ValueError("--from-date must be <= --to-date")

    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=Path(args.market_db),
            oos_data_db=Path(args.oos_db),
        )
    )
    storage.init_schema()
    client = NSEBhavcopyClient()

    days = _trading_weekdays(start, end)
    rows_written_total = 0
    failed_days = 0

    for idx, dt in enumerate(days, start=1):
        try:
            frame = client.fetch(dt)
            rows_written_total += storage.write_daily_bhavcopy(frame, trade_date=pd.Timestamp(dt))
        except BhavcopyError as exc:
            failed_days += 1
            print(f"bhavcopy_fetch_error {dt}: {exc}")
        if idx % 20 == 0:
            print(f"processed_days={idx}/{len(days)}")

    print(
        f"bhavcopy_fetch_summary: from={args.from_date} to={args.to_date} "
        f"attempted_days={len(days)} failed_days={failed_days} rows_written={rows_written_total}"
    )


if __name__ == "__main__":
    main()
