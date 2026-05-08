from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import time
from typing import Callable, TypeVar

import pandas as pd

from trading_system.data.auditor import DataQualityAuditor
from trading_system.data.auth import SmartAPIAuthConfig, SmartAPISessionManager
from trading_system.data.bhavcopy import BhavcopyError, NSEBhavcopyClient
from trading_system.data.calendar import load_calendar_config
from trading_system.data.fetcher import SmartAPIDataFetcher
from trading_system.data.incremental import compute_fetch_window
from trading_system.data.pipeline import IngestionRequest, IngestionResult, run_symbol_ingestion
from trading_system.data.storage import DuckDBStorage, StoragePaths
from trading_system.data.sync import run_date_tags_sync, run_vix_sync
from trading_system.data.universe import UniverseFilters, filter_nifty500_universe
from trading_system.data.vix import IndiaVIXError, NSEIndiaVIXClient

T = TypeVar("T")


@dataclass(slots=True)
class SymbolJob:
    symbol: str
    symboltoken: str
    exchange: str = "NSE"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Phase 1 data ingestion: fetch -> audit -> store -> sync aux data."
    )
    parser.add_argument("--from-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--interval", default="5min", help="Candle interval (e.g. 5min)")
    parser.add_argument(
        "--symbols",
        default="",
        help="Comma-separated symbols (e.g. RELIANCE,TCS). "
        "If provided, tokens are resolved with SmartAPI searchScrip.",
    )
    parser.add_argument(
        "--universe-csv",
        default="",
        help="CSV with at least 'symbol' column. Optional 'symboltoken' and filter columns.",
    )
    parser.add_argument(
        "--apply-universe-filters",
        action="store_true",
        help="Apply Phase 1 universe filters if CSV has required columns.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit symbols after filtering/resolution (0 means no limit).",
    )
    parser.add_argument("--market-db", default="data/market_data.duckdb")
    parser.add_argument("--oos-db", default="data/oos_data.duckdb")
    parser.add_argument("--calendar-config", default="config/event_calendar.yaml")
    parser.add_argument(
        "--summary-csv",
        default="data/phase1_ingestion_summary.csv",
        help="Output summary CSV path.",
    )
    parser.add_argument(
        "--sync-vix",
        action="store_true",
        help="Fetch and store India VIX between from-date and to-date.",
    )
    parser.add_argument(
        "--sync-date-tags",
        action="store_true",
        help="Generate date tags from fetched trading dates and calendar config.",
    )
    parser.add_argument(
        "--sync-bhavcopy-last-n",
        type=int,
        default=0,
        help="Download and store bhavcopy for last N fetched trading days (0 disables).",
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


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


def _is_rate_limit_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "exceeding access rate" in msg or "rate limit" in msg or "too many requests" in msg


def _run_with_backoff(
    op_name: str,
    fn: Callable[[], T],
    retries: int,
    backoff_seconds: float,
) -> T:
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if not _is_rate_limit_error(exc) or attempt >= retries:
                raise
            delay = backoff_seconds * (2 ** (attempt - 1))
            print(f"{op_name}: rate limited (attempt {attempt}/{retries}), retrying in {delay:.1f}s")
            time.sleep(delay)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"{op_name} failed unexpectedly")


def _resolve_symbol_token(
    client: object,
    symbol: str,
    exchange: str = "NSE",
    retries: int = 5,
    backoff_seconds: float = 2.0,
) -> str:
    search = getattr(client, "searchScrip")
    response = _run_with_backoff(
        op_name=f"searchScrip({exchange},{symbol})",
        fn=lambda: search(exchange, symbol),
        retries=retries,
        backoff_seconds=backoff_seconds,
    )
    if not isinstance(response, dict) or response.get("status") is not True:
        raise RuntimeError(f"searchScrip failed for {symbol}: {response}")
    data = response.get("data") or []
    if not data:
        raise RuntimeError(f"No token found for {symbol} on {exchange}")

    symbol_upper = symbol.upper()
    for row in data:
        trading_symbol = str(row.get("tradingsymbol", "")).upper()
        token = row.get("symboltoken")
        if token and trading_symbol.startswith(symbol_upper):
            return str(token)
    return str(data[0]["symboltoken"])


def _load_jobs_from_csv(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if "symbol" not in frame.columns:
        raise ValueError("universe CSV must contain 'symbol' column")
    frame["symbol"] = frame["symbol"].astype(str).str.strip().str.upper()
    frame = frame[frame["symbol"] != ""].copy()
    return frame


def _load_token_cache(path: Path) -> dict[tuple[str, str], str]:
    if not path.exists():
        return {}
    frame = pd.read_csv(path)
    required = {"symbol", "exchange", "symboltoken"}
    if not required.issubset(set(frame.columns)):
        return {}
    out: dict[tuple[str, str], str] = {}
    for row in frame.to_dict(orient="records"):
        symbol = str(row.get("symbol", "")).strip().upper()
        exchange = str(row.get("exchange", "NSE")).strip().upper() or "NSE"
        token = str(row.get("symboltoken", "")).strip()
        if symbol and token:
            out[(exchange, symbol)] = token
    return out


def _write_token_cache(path: Path, cache: dict[tuple[str, str], str]) -> None:
    rows = [
        {"exchange": ex, "symbol": sym, "symboltoken": tok}
        for (ex, sym), tok in sorted(cache.items())
    ]
    frame = pd.DataFrame(rows, columns=["exchange", "symbol", "symboltoken"])
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def _apply_filters_if_requested(frame: pd.DataFrame, as_of_date: datetime) -> pd.DataFrame:
    filters = UniverseFilters(
        min_avg_daily_value_inr=10_00_00_000,
        min_listing_years=3,
        price_min=50.0,
        exclude_under_surveillance=True,
        exclude_asm_gsm_stocks=True,
    )
    return filter_nifty500_universe(frame, as_of_date=pd.Timestamp(as_of_date), filters=filters)


def _build_jobs(
    frame: pd.DataFrame,
    client: object,
    search_retries: int,
    search_backoff_seconds: float,
    token_cache: dict[tuple[str, str], str] | None = None,
) -> list[SymbolJob]:
    jobs: list[SymbolJob] = []
    has_token = "symboltoken" in frame.columns
    cache = token_cache if token_cache is not None else {}
    for row in frame.to_dict(orient="records"):
        symbol = str(row["symbol"]).strip().upper()
        exchange = str(row.get("exchange", "NSE")).strip().upper() or "NSE"
        token = str(row.get("symboltoken", "")).strip() if has_token else ""
        if token:
            cache[(exchange, symbol)] = token
        if not token:
            token = cache.get((exchange, symbol), "")
        if not token:
            token = _resolve_symbol_token(
                client,
                symbol=symbol,
                exchange=exchange,
                retries=search_retries,
                backoff_seconds=search_backoff_seconds,
            )
            cache[(exchange, symbol)] = token
        jobs.append(SymbolJob(symbol=symbol, symboltoken=token, exchange=exchange))
    return jobs


def _run_symbol_jobs(
    jobs: list[SymbolJob],
    fetcher: SmartAPIDataFetcher,
    storage: DuckDBStorage,
    interval: str,
    from_dt: datetime,
    to_dt: datetime,
    sleep_seconds: float,
    fetch_retries: int,
    fetch_backoff_seconds: float,
) -> tuple[list[dict[str, object]], list[date]]:
    auditor = DataQualityAuditor()
    results: list[dict[str, object]] = []
    trading_dates: set[date] = set()

    for idx, job in enumerate(jobs, start=1):
        min_existing, max_existing, existing_rows = storage.read_price_coverage(
            symbol=job.symbol,
            interval=interval,
            start_ts=pd.Timestamp(from_dt),
            end_ts=pd.Timestamp(to_dt),
        )
        eff_from, eff_to, fetch_mode = compute_fetch_window(
            min_existing=min_existing,
            max_existing=max_existing,
            from_dt=from_dt,
            to_dt=to_dt,
            interval=interval,
        )
        if eff_from is None or eff_to is None:
            out = IngestionResult(
                symbol=job.symbol,
                rows_fetched=0,
                rows_written=0,
                excluded=True,
                exclusion_reasons=["already_ingested"],
                report=None,
            )
            elapsed = 0.0
            reasons = ",".join(out.exclusion_reasons)
            print(
                f"[{idx}/{len(jobs)}] {job.symbol} token={job.symboltoken} "
                f"fetched={out.rows_fetched} written={out.rows_written} "
                f"excluded={out.excluded} reasons={reasons} "
                f"elapsed={elapsed}s"
            )
            results.append(
                {
                    "symbol": job.symbol,
                    "symboltoken": job.symboltoken,
                    "exchange": job.exchange,
                    "rows_fetched": out.rows_fetched,
                    "rows_written": out.rows_written,
                    "excluded": out.excluded,
                    "exclusion_reasons": reasons,
                    "error": "",
                    "fetch_mode": fetch_mode,
                    "existing_rows": existing_rows,
                    "effective_from": "",
                    "effective_to": "",
                }
            )
            continue

        request = IngestionRequest(
            symbol=job.symbol,
            symboltoken=job.symboltoken,
            exchange=job.exchange,
            interval=interval,
            from_dt=eff_from,
            to_dt=eff_to,
        )

        started = time.perf_counter()
        error_message = ""
        try:
            out: IngestionResult = _run_with_backoff(
                op_name=f"fetch({job.symbol})",
                fn=lambda: run_symbol_ingestion(
                    request=request,
                    fetcher=fetcher,
                    auditor=auditor,
                    storage=storage,
                ),
                retries=fetch_retries,
                backoff_seconds=fetch_backoff_seconds,
            )
            if not out.excluded and out.rows_written > 0:
                rows = storage.read_prices(job.symbol, interval)
                if not rows.empty:
                    trading_dates.update(pd.to_datetime(rows["date"]).dt.date.tolist())
        except Exception as exc:
            out = IngestionResult(
                symbol=job.symbol,
                rows_fetched=0,
                rows_written=0,
                excluded=True,
                exclusion_reasons=["runtime_error"],
                report=None,
            )
            error_message = str(exc)

        elapsed = round(time.perf_counter() - started, 2)
        reasons = ",".join(out.exclusion_reasons)
        print(
            f"[{idx}/{len(jobs)}] {job.symbol} token={job.symboltoken} "
            f"fetched={out.rows_fetched} written={out.rows_written} "
            f"excluded={out.excluded} reasons={reasons or '-'} "
            f"elapsed={elapsed}s"
        )
        if error_message:
            print(f"  error: {error_message}")

        results.append(
            {
                "symbol": job.symbol,
                "symboltoken": job.symboltoken,
                "exchange": job.exchange,
                "rows_fetched": out.rows_fetched,
                "rows_written": out.rows_written,
                "excluded": out.excluded,
                "exclusion_reasons": reasons,
                "error": error_message,
                "fetch_mode": fetch_mode,
                "existing_rows": existing_rows,
                "effective_from": eff_from.strftime("%Y-%m-%d %H:%M"),
                "effective_to": eff_to.strftime("%Y-%m-%d %H:%M"),
            }
        )
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    return results, sorted(trading_dates)


def _sync_auxiliary(
    args: argparse.Namespace,
    storage: DuckDBStorage,
    trading_dates: list[date],
    from_dt: datetime,
    to_dt: datetime,
) -> None:
    if args.sync_vix:
        vix = NSEIndiaVIXClient()
        try:
            result = run_vix_sync(storage, vix, from_dt.date(), to_dt.date())
            print(f"vix_sync: rows_written={result.rows_written}")
        except IndiaVIXError as exc:
            print(f"vix_sync_error: {exc}")

    if args.sync_date_tags:
        if not trading_dates:
            print("date_tags_sync: skipped (no trading dates from ingestion)")
        else:
            config = load_calendar_config(args.calendar_config)
            result = run_date_tags_sync(storage, trading_dates=trading_dates, config=config)
            print(f"date_tags_sync: rows_written={result.rows_written}")

    if args.sync_bhavcopy_last_n > 0:
        if not trading_dates:
            print("bhavcopy_sync: skipped (no trading dates from ingestion)")
        else:
            client = NSEBhavcopyClient()
            target_days = trading_dates[-args.sync_bhavcopy_last_n :]
            written_total = 0
            failed = 0
            for dt in target_days:
                try:
                    payload = client.fetch(dt)
                    written = storage.write_daily_bhavcopy(payload, trade_date=pd.Timestamp(dt))
                    written_total += written
                except BhavcopyError as exc:
                    failed += 1
                    print(f"bhavcopy_sync_error {dt}: {exc}")
            print(
                f"bhavcopy_sync: days_attempted={len(target_days)} rows_written={written_total} "
                f"days_failed={failed}"
            )


def main() -> None:
    args = _build_parser().parse_args()
    from_dt = _parse_date(args.from_date)
    to_dt = _parse_date(args.to_date)
    if from_dt > to_dt:
        raise ValueError("--from-date must be <= --to-date")

    cfg = SmartAPIAuthConfig.from_env()
    client, _session = SmartAPISessionManager(cfg).create_authenticated_client()
    fetcher = SmartAPIDataFetcher(client)

    market_db = Path(args.market_db)
    oos_db = Path(args.oos_db)
    storage = DuckDBStorage(StoragePaths(market_data_db=market_db, oos_data_db=oos_db))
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

    print(f"starting_ingestion: symbols={len(jobs)} from={args.from_date} to={args.to_date}")
    rows, trading_dates = _run_symbol_jobs(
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
        "ingestion_summary: "
        f"total={len(summary_df)} "
        f"written_ok={(summary_df['rows_written'] > 0).sum()} "
        f"excluded={(summary_df['excluded']).sum()} "
        f"errors={(summary_df['error'] != '').sum()}"
    )

    _sync_auxiliary(
        args=args,
        storage=storage,
        trading_dates=trading_dates,
        from_dt=from_dt,
        to_dt=to_dt,
    )


if __name__ == "__main__":
    main()
