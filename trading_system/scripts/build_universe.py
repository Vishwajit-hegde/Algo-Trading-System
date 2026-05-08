from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Callable, TypeVar

import pandas as pd
import requests

from trading_system.data.auth import SmartAPIAuthConfig, SmartAPISessionManager

T = TypeVar("T")


@dataclass(slots=True)
class UniverseRow:
    symbol: str
    exchange: str
    symboltoken: str


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build full Nifty500 universe CSV with SmartAPI tokens."
    )
    parser.add_argument(
        "--output-csv",
        default="config/universe_full.csv",
        help="Output universe CSV path.",
    )
    parser.add_argument(
        "--token-cache-csv",
        default="data/symbol_token_cache.csv",
        help="CSV cache for symbol->token mappings.",
    )
    parser.add_argument(
        "--exchange",
        default="NSE",
        choices=["NSE", "BSE"],
        help="Exchange for token resolution and output.",
    )
    parser.add_argument(
        "--search-retries",
        type=int,
        default=8,
        help="Retry count for token lookups on rate-limit responses.",
    )
    parser.add_argument(
        "--search-backoff-seconds",
        type=float,
        default=3.0,
        help="Base backoff (seconds) for token lookup retries.",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=1.0,
        help="Pause between token lookups to avoid rate limits.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional symbol limit for smoke tests (0 = all).",
    )
    return parser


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


def _fetch_nifty500_symbols() -> list[str]:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json,text/plain,*/*",
            "Referer": "https://www.nseindia.com/",
        }
    )
    # Warm-up call for NSE cookies
    session.get("https://www.nseindia.com", timeout=30)
    resp = session.get(
        "https://www.nseindia.com/api/equity-stockIndices",
        params={"index": "NIFTY 500"},
        timeout=30,
    )
    resp.raise_for_status()
    payload = resp.json()
    records = payload.get("data")
    if not isinstance(records, list):
        raise RuntimeError("Unexpected NSE Nifty500 payload structure")

    symbols: list[str] = []
    for row in records:
        symbol = str(row.get("symbol", "")).strip().upper()
        if symbol:
            symbols.append(symbol)
    deduped = sorted(set(symbols))
    if not deduped:
        raise RuntimeError("NSE returned empty Nifty500 list")
    return deduped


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


def _resolve_symbol_token(
    client: object,
    exchange: str,
    symbol: str,
    retries: int,
    backoff_seconds: float,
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


def main() -> None:
    args = _build_parser().parse_args()
    symbols = _fetch_nifty500_symbols()
    if args.limit > 0:
        symbols = symbols[: args.limit]
    print(f"nifty500_symbols: count={len(symbols)}")

    cfg = SmartAPIAuthConfig.from_env()
    client, _session = SmartAPISessionManager(cfg).create_authenticated_client()

    cache_path = Path(args.token_cache_csv)
    cache = _load_token_cache(cache_path)
    before = len(cache)

    rows: list[UniverseRow] = []
    for idx, symbol in enumerate(symbols, start=1):
        key = (args.exchange, symbol)
        token = cache.get(key, "")
        if not token:
            try:
                token = _resolve_symbol_token(
                    client=client,
                    exchange=args.exchange,
                    symbol=symbol,
                    retries=args.search_retries,
                    backoff_seconds=args.search_backoff_seconds,
                )
                cache[key] = token
            except Exception as exc:
                print(f"[{idx}/{len(symbols)}] {symbol}: token lookup failed: {exc}")
                continue
        rows.append(UniverseRow(symbol=symbol, exchange=args.exchange, symboltoken=token))
        print(f"[{idx}/{len(symbols)}] {symbol} -> {token}")
        if args.sleep_seconds > 0:
            time.sleep(args.sleep_seconds)

    out_path = Path(args.output_csv)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df = pd.DataFrame(
        [{"symbol": r.symbol, "exchange": r.exchange, "symboltoken": r.symboltoken} for r in rows]
    ).sort_values("symbol")
    out_df.to_csv(out_path, index=False)
    _write_token_cache(cache_path, cache)

    print(
        f"universe_output: path={out_path} rows={len(out_df)} "
        f"token_cache_before={before} token_cache_after={len(cache)}"
    )


if __name__ == "__main__":
    main()
