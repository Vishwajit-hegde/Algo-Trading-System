from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

from trading_system.data.auth import SmartAPIAuthConfig, SmartAPISessionManager
from trading_system.data.fetcher import SmartAPIDataFetcher
from trading_system.data.storage import DuckDBStorage, StoragePaths
from trading_system.scripts.phase1_fetch import (
    _apply_filters_if_requested,
    _build_jobs,
    _load_jobs_from_csv,
    _load_token_cache,
    _parse_date,
    _run_symbol_jobs,
    _write_token_cache,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch intraday prices from SmartAPI and store in DuckDB."
    )
    parser.add_argument("--from-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--interval", default="5min", help="Candle interval (e.g. 5min, 15min)")
    parser.add_argument(
        "--symbols",
        default="",
        help="Comma-separated symbols (e.g. RELIANCE,TCS).",
    )
    parser.add_argument(
        "--universe-csv",
        default="",
        help="CSV with at least 'symbol' column. Optional 'symboltoken' and 'exchange'.",
    )
    parser.add_argument(
        "--apply-universe-filters",
        action="store_true",
        help="Apply universe filters if required columns exist in CSV.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit symbols after filtering/resolution (0 means no limit).",
    )
    parser.add_argument("--market-db", default="data/market_data.duckdb")
    parser.add_argument("--oos-db", default="data/oos_data.duckdb")
    parser.add_argument(
        "--summary-csv",
        default="data/intraday_ingestion_summary.csv",
        help="Output summary CSV path.",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=0.2,
        help="Pause between symbol calls to reduce API pressure.",
    )
    parser.add_argument(
        "--search-retries",
        type=int,
        default=5,
        help="Retry count for token resolution/search calls on rate-limit errors.",
    )
    parser.add_argument(
        "--search-backoff-seconds",
        type=float,
        default=2.0,
        help="Base backoff in seconds for search retries (exponential).",
    )
    parser.add_argument(
        "--fetch-retries",
        type=int,
        default=3,
        help="Retry count for candle fetch/audit/store on rate-limit errors.",
    )
    parser.add_argument(
        "--fetch-backoff-seconds",
        type=float,
        default=3.0,
        help="Base backoff in seconds for fetch retries (exponential).",
    )
    parser.add_argument(
        "--token-cache-csv",
        default="data/symbol_token_cache.csv",
        help="CSV cache for symbol->token mapping to avoid repeated search calls.",
    )
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    from_dt: datetime = _parse_date(args.from_date)
    to_dt: datetime = _parse_date(args.to_date)
    if from_dt > to_dt:
        raise ValueError("--from-date must be <= --to-date")

    cfg = SmartAPIAuthConfig.from_env()
    client, _session = SmartAPISessionManager(cfg).create_authenticated_client()
    fetcher = SmartAPIDataFetcher(client)

    storage = DuckDBStorage(
        StoragePaths(
            market_data_db=Path(args.market_db),
            oos_data_db=Path(args.oos_db),
        )
    )
    storage.init_schema()

    if args.universe_csv:
        frame = _load_jobs_from_csv(Path(args.universe_csv))
    elif args.symbols:
        symbols = [x.strip().upper() for x in args.symbols.split(",") if x.strip()]
        frame = pd.DataFrame({"symbol": symbols})
    else:
        raise ValueError("Provide either --symbols or --universe-csv")

    if args.apply_universe_filters:
        frame = _apply_filters_if_requested(frame, as_of_date=to_dt)
    if args.limit > 0:
        frame = frame.head(args.limit).copy()

    token_cache_path = Path(args.token_cache_csv)
    token_cache = _load_token_cache(token_cache_path)
    before_cache_size = len(token_cache)
    jobs = _build_jobs(
        frame,
        client=client,
        search_retries=args.search_retries,
        search_backoff_seconds=args.search_backoff_seconds,
        token_cache=token_cache,
    )
    _write_token_cache(token_cache_path, token_cache)
    print(
        f"token_cache: path={token_cache_path} entries_before={before_cache_size} "
        f"entries_after={len(token_cache)}"
    )
    if not jobs:
        raise ValueError("No symbols to process after parsing/filtering.")

    print(f"starting_intraday_fetch: symbols={len(jobs)} from={args.from_date} to={args.to_date}")
    rows, _trading_dates = _run_symbol_jobs(
        jobs=jobs,
        fetcher=fetcher,
        storage=storage,
        interval=args.interval,
        from_dt=from_dt,
        to_dt=to_dt,
        sleep_seconds=args.sleep_seconds,
        fetch_retries=args.fetch_retries,
        fetch_backoff_seconds=args.fetch_backoff_seconds,
    )

    summary_df = pd.DataFrame(rows)
    summary_path = Path(args.summary_csv)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(summary_path, index=False)
    print(f"summary_csv: {summary_path}")
    print(
        "intraday_fetch_summary: "
        f"total={len(summary_df)} "
        f"written_ok={(summary_df['rows_written'] > 0).sum()} "
        f"excluded={(summary_df['excluded']).sum()} "
        f"errors={(summary_df['error'] != '').sum()}"
    )


if __name__ == "__main__":
    main()
