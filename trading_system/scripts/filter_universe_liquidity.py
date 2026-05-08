from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from trading_system.data.bhavcopy import BhavcopyError, NSEBhavcopyClient


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Filter universe by average daily traded value using NSE bhavcopy."
    )
    parser.add_argument(
        "--input-csv",
        default="config/universe_full.csv",
        help="Input universe CSV with at least 'symbol' column.",
    )
    parser.add_argument(
        "--output-csv",
        default="config/universe_filtered_liquid.csv",
        help="Output filtered CSV path.",
    )
    parser.add_argument(
        "--as-of-date",
        default=date.today().strftime("%Y-%m-%d"),
        help="As-of date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=120,
        help="Calendar days to scan backwards for bhavcopy history.",
    )
    parser.add_argument(
        "--min-avg-daily-value-inr",
        type=float,
        default=10_00_00_000,
        help="Liquidity threshold in INR (default 10 crore).",
    )
    parser.add_argument(
        "--min-coverage-days",
        type=int,
        default=40,
        help="Minimum bhavcopy days required for a symbol.",
    )
    parser.add_argument(
        "--debug-enriched-csv",
        default="data/universe_liquidity_enriched.csv",
        help="Write enriched pre-filter metrics CSV for diagnostics.",
    )
    return parser


def _load_universe(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if "symbol" not in frame.columns:
        raise ValueError("Input CSV must include 'symbol' column")
    frame["symbol"] = frame["symbol"].astype(str).str.strip().str.upper()
    frame = frame[frame["symbol"] != ""].drop_duplicates(subset=["symbol"]).copy()
    return frame


def _candidate_days(as_of: date, lookback_days: int) -> list[date]:
    start = as_of - timedelta(days=lookback_days)
    days: list[date] = []
    cur = start
    while cur <= as_of:
        if cur.weekday() < 5:  # Mon-Fri
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _collect_liquidity(symbols: set[str], days: list[date]) -> tuple[pd.DataFrame, int, int]:
    client = NSEBhavcopyClient()
    rows: list[pd.DataFrame] = []
    success_days = 0
    failed_days = 0
    for idx, dt in enumerate(days, start=1):
        try:
            df = client.fetch(dt)
        except BhavcopyError:
            failed_days += 1
            continue
        success_days += 1
        slim = df.loc[df["symbol"].isin(symbols), ["symbol", "official_close", "volume"]].copy()
        if slim.empty:
            continue
        slim["date"] = dt
        slim["daily_value_inr"] = slim["official_close"] * slim["volume"]
        rows.append(slim)
        if idx % 20 == 0:
            print(f"processed_days={idx}/{len(days)}")
    if not rows:
        return (
            pd.DataFrame(columns=["symbol", "avg_daily_value_inr", "bhavcopy_days_available"]),
            success_days,
            failed_days,
        )

    all_rows = pd.concat(rows, ignore_index=True)
    grouped = (
        all_rows.groupby("symbol", as_index=False)
        .agg(
            avg_daily_value_inr=("daily_value_inr", "mean"),
            bhavcopy_days_available=("date", "nunique"),
            latest_close=("official_close", "last"),
        )
        .sort_values("avg_daily_value_inr", ascending=False)
    )
    return grouped, success_days, failed_days


def main() -> None:
    args = _build_parser().parse_args()
    as_of = pd.Timestamp(args.as_of_date).date()

    universe = _load_universe(Path(args.input_csv))
    symbols = set(universe["symbol"].tolist())
    days = _candidate_days(as_of=as_of, lookback_days=args.lookback_days)
    metrics, success_days, failed_days = _collect_liquidity(symbols=symbols, days=days)
    print(
        f"bhavcopy_scan: attempted={len(days)} success_days={success_days} failed_days={failed_days}"
    )
    if success_days == 0:
        raise RuntimeError(
            "No bhavcopy days downloaded successfully. NSE likely blocked/rejected requests. "
            "Try again later or with smaller lookback."
        )

    enriched = universe.merge(metrics, on="symbol", how="left")
    enriched["avg_daily_value_inr"] = pd.to_numeric(
        enriched["avg_daily_value_inr"], errors="coerce"
    ).fillna(0.0)
    enriched["bhavcopy_days_available"] = pd.to_numeric(
        enriched["bhavcopy_days_available"], errors="coerce"
    ).fillna(0).astype(int)
    debug_path = Path(args.debug_enriched_csv)
    debug_path.parent.mkdir(parents=True, exist_ok=True)
    enriched.sort_values("avg_daily_value_inr", ascending=False).to_csv(debug_path, index=False)
    print(f"debug_enriched_csv: {debug_path}")

    filtered = enriched[
        (enriched["avg_daily_value_inr"] >= args.min_avg_daily_value_inr)
        & (enriched["bhavcopy_days_available"] >= args.min_coverage_days)
    ].copy()

    output_path = Path(args.output_csv)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    filtered.sort_values("avg_daily_value_inr", ascending=False).to_csv(output_path, index=False)

    print(
        f"universe_liquidity_filter: input={len(universe)} output={len(filtered)} "
        f"threshold={args.min_avg_daily_value_inr:.0f} coverage>={args.min_coverage_days}"
    )
    print(f"output_csv: {output_path}")


if __name__ == "__main__":
    main()
