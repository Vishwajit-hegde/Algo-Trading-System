from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from trading_system.data.storage import DuckDBStorage, StoragePaths
from trading_system.data.sync import run_vix_sync
from trading_system.data.vix import IndiaVIXError, NSEIndiaVIXClient


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fetch India VIX daily data into DuckDB.")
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
    client = NSEIndiaVIXClient()
    try:
        result = run_vix_sync(storage, client, start_date=start, end_date=end)
    except IndiaVIXError as exc:
        raise RuntimeError(f"VIX fetch failed: {exc}") from exc

    print(
        f"vix_fetch_summary: from={args.from_date} to={args.to_date} rows_written={result.rows_written}"
    )


if __name__ == "__main__":
    main()
