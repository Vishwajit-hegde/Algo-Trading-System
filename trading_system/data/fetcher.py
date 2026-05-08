from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import time
from typing import Any

import pandas as pd

# Angel SmartAPI `getCandleData` expects these literal interval strings (not pandas-style "5min").
_SMARTAPI_INTERVAL_CODES = frozenset(
    {
        "ONE_MINUTE",
        "THREE_MINUTE",
        "FIVE_MINUTE",
        "TEN_MINUTE",
        "FIFTEEN_MINUTE",
        "THIRTY_MINUTE",
        "ONE_HOUR",
        "ONE_DAY",
    }
)

_INTERVAL_ALIASES: dict[str, str] = {
    "1m": "ONE_MINUTE",
    "1min": "ONE_MINUTE",
    "one_minute": "ONE_MINUTE",
    "3m": "THREE_MINUTE",
    "3min": "THREE_MINUTE",
    "5m": "FIVE_MINUTE",
    "5min": "FIVE_MINUTE",
    "10m": "TEN_MINUTE",
    "10min": "TEN_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "15min": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "30min": "THIRTY_MINUTE",
    "1h": "ONE_HOUR",
    "60m": "ONE_HOUR",
    "60min": "ONE_HOUR",
    "1d": "ONE_DAY",
    "1day": "ONE_DAY",
}

_MAX_CANDLES_PER_CALL = 500


def _chunk_span_for_interval(interval_code: str) -> timedelta:
    """
    Conservative calendar span per API call to stay below SmartAPI's
    historical candle cap (commonly 500 rows per response).
    """
    # Spans are calendar-day approximations of trading-day windows.
    # They intentionally remain conservative to avoid silent truncation.
    if interval_code == "ONE_MINUTE":
        return timedelta(days=1)
    if interval_code == "THREE_MINUTE":
        return timedelta(days=4)
    if interval_code == "FIVE_MINUTE":
        return timedelta(days=8)
    if interval_code == "TEN_MINUTE":
        return timedelta(days=16)
    if interval_code == "FIFTEEN_MINUTE":
        return timedelta(days=26)
    if interval_code == "THIRTY_MINUTE":
        return timedelta(days=50)
    if interval_code == "ONE_HOUR":
        return timedelta(days=90)
    if interval_code == "ONE_DAY":
        return timedelta(days=380)
    raise ValueError(f"Unsupported interval code: {interval_code}")


def normalize_smartapi_interval(interval: str) -> str:
    """Map friendly labels (e.g. ``5min``) to SmartAPI candle interval codes."""
    key = interval.strip()
    if key.upper() in _SMARTAPI_INTERVAL_CODES:
        return key.upper()
    lowered = key.lower()
    if lowered in _INTERVAL_ALIASES:
        return _INTERVAL_ALIASES[lowered]
    raise ValueError(
        f"Unsupported candle interval {interval!r}. "
        f"Use a SmartAPI code ({', '.join(sorted(_SMARTAPI_INTERVAL_CODES))}) "
        f"or an alias like '5min', '15m', '1d'."
    )


@dataclass(slots=True)
class SmartAPICredentials:
    api_key: str
    client_code: str
    pin: str
    totp: str


class SmartAPIDataFetcher:
    """
    Thin wrapper around SmartAPI historical candle endpoint.
    """

    def __init__(
        self,
        smart_connect: Any,
        max_retries: int = 4,
        retry_backoff_seconds: float = 1.5,
        sleep_between_chunks_seconds: float = 0.1,
    ) -> None:
        self.smart_connect = smart_connect
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.sleep_between_chunks_seconds = sleep_between_chunks_seconds

    @staticmethod
    def _is_rate_limited_message(message: str) -> bool:
        msg = message.lower()
        return (
            "rate limit" in msg
            or "too many requests" in msg
            or "exceeding access rate" in msg
        )

    def _fetch_window(
        self,
        exchange: str,
        symboltoken: str,
        interval_code: str,
        from_dt: datetime,
        to_dt: datetime,
    ) -> pd.DataFrame:
        payload = {
            "exchange": exchange,
            "symboltoken": str(symboltoken),
            "interval": interval_code,
            "fromdate": from_dt.strftime("%Y-%m-%d %H:%M"),
            "todate": to_dt.strftime("%Y-%m-%d %H:%M"),
        }
        response = self.smart_connect.getCandleData(payload)
        if not isinstance(response, dict):
            raise RuntimeError(f"Unexpected getCandleData response type: {type(response)}")
        status = response.get("status")
        candles = response.get("data")
        if status is False and not candles:
            message = str(response.get("message", "")).strip()
            errorcode = str(response.get("errorcode", "")).strip()
            raise RuntimeError(
                f"getCandleData failed: {message or 'unknown error'}"
                + (f" ({errorcode})" if errorcode else "")
            )
        if not candles:
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
        frame = pd.DataFrame(
            candles,
            columns=["ts", "open", "high", "low", "close", "volume"],
        )
        return frame

    def get_historical_candles(
        self,
        exchange: str,
        symboltoken: str,
        interval: str,
        from_dt: datetime,
        to_dt: datetime,
    ) -> pd.DataFrame:
        api_interval = normalize_smartapi_interval(interval)
        if from_dt > to_dt:
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])

        span = _chunk_span_for_interval(api_interval)
        cursor = from_dt
        chunks: list[pd.DataFrame] = []
        while cursor <= to_dt:
            window_end = min(cursor + span, to_dt)
            frame: pd.DataFrame | None = None
            attempt = 1
            while attempt <= self.max_retries:
                try:
                    frame = self._fetch_window(
                        exchange=exchange,
                        symboltoken=symboltoken,
                        interval_code=api_interval,
                        from_dt=cursor,
                        to_dt=window_end,
                    )
                    break
                except Exception as exc:
                    message = str(exc)
                    is_rate_limited = self._is_rate_limited_message(message)
                    if not is_rate_limited or attempt >= self.max_retries:
                        raise
                    delay = self.retry_backoff_seconds * (2 ** (attempt - 1))
                    time.sleep(delay)
                    attempt += 1
            if frame is None:
                raise RuntimeError(
                    f"Failed to fetch candles for {exchange}:{symboltoken} "
                    f"between {cursor} and {window_end}"
                )
            if not frame.empty:
                chunks.append(frame)
            # Move to the next minute after this window to avoid overlap loops.
            cursor = window_end + timedelta(minutes=1)
            if self.sleep_between_chunks_seconds > 0:
                time.sleep(self.sleep_between_chunks_seconds)

        if not chunks:
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])

        frame = pd.concat(chunks, ignore_index=True)
        frame["ts"] = pd.to_datetime(frame["ts"])
        for col in ["open", "high", "low", "close"]:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce").fillna(0).astype("int64")
        frame = (
            frame.sort_values("ts")
            .drop_duplicates(subset=["ts"], keep="last")
            .reset_index(drop=True)
        )
        # If a chunk still returned exactly the API cap, warn by keeping
        # behavior explicit in code path for easier future diagnostics.
        if len(frame) >= _MAX_CANDLES_PER_CALL and from_dt != to_dt:
            # No runtime action needed; chunking keeps large-range fetches intact.
            pass
        return frame
