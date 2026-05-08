from __future__ import annotations

from datetime import date
import re
import time

import pandas as pd
import requests


def classify_vix_regime(vix: float) -> str:
    if vix < 13:
        return "low"
    if vix < 18:
        return "normal"
    if vix < 25:
        return "elevated"
    return "extreme"


class IndiaVIXError(RuntimeError):
    pass


class NSEIndiaVIXClient:
    """
    Thin client for NSE historical index endpoint.
    """

    BASE_URL = "https://www.nseindia.com/api/historical/indicesHistory"

    def __init__(
        self,
        timeout_seconds: int = 30,
        max_attempts: int = 3,
        retry_delay_seconds: float = 1.5,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max(1, max_attempts)
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)
        self.session = requests.Session()
        self._session_warmed = False
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.nseindia.com/",
                "Connection": "keep-alive",
            }
        )

    def _warm_session(self) -> None:
        if self._session_warmed:
            return
        # NSE APIs can reject direct calls until cookies are established.
        self.session.get("https://www.nseindia.com/", timeout=self.timeout_seconds)
        self._session_warmed = True

    def fetch(self, start_date: date, end_date: date) -> pd.DataFrame:
        params = {
            "indexType": "INDIA VIX",
            "from": start_date.strftime("%d-%m-%Y"),
            "to": end_date.strftime("%d-%m-%Y"),
        }
        attempts: list[str] = []
        last_response_text = ""
        self._warm_session()
        for attempt in range(1, self.max_attempts + 1):
            try:
                resp = self.session.get(self.BASE_URL, params=params, timeout=self.timeout_seconds)
            except requests.RequestException as exc:
                attempts.append(f"attempt {attempt}: request error {type(exc).__name__}: {exc}")
                if attempt < self.max_attempts and self.retry_delay_seconds > 0:
                    time.sleep(self.retry_delay_seconds)
                continue

            if resp.status_code in (401, 403):
                # Refresh cookies and retry once within the same attempt.
                self._session_warmed = False
                self._warm_session()
                resp = self.session.get(self.BASE_URL, params=params, timeout=self.timeout_seconds)

            if resp.status_code == 200:
                payload = resp.json()
                return self._normalize(payload)

            last_response_text = resp.text or ""
            snippet = (resp.text or "")[:120].replace("\n", " ").strip()
            attempts.append(f"attempt {attempt}: status {resp.status_code} {snippet}")
            if resp.status_code not in (429, 500, 502, 503, 504):
                break
            if attempt < self.max_attempts and self.retry_delay_seconds > 0:
                time.sleep(self.retry_delay_seconds)

        nse_block_hint = ""
        if "<html" in last_response_text.lower():
            title_match = re.search(r"<title>(.*?)</title>", last_response_text, flags=re.IGNORECASE | re.DOTALL)
            title = title_match.group(1).strip() if title_match else ""
            nse_block_hint = (
                " NSE returned an HTML block page"
                + (f" ({title})." if title else ".")
                + " This is usually temporary anti-bot protection; retry later or from a different network."
            )
        raise IndiaVIXError(f"Failed to fetch India VIX. Attempts: {' | '.join(attempts)}.{nse_block_hint}")

    def _normalize(self, payload: dict) -> pd.DataFrame:
        records = payload.get("data")
        if not isinstance(records, list):
            raise IndiaVIXError("Unexpected India VIX payload structure")
        if len(records) == 0:
            return pd.DataFrame(columns=["date", "vix_open", "vix_high", "vix_low", "vix_close", "regime"])

        frame = pd.DataFrame(records)
        colmap = {
            "CH_TIMESTAMP": "date",
            "CH_OPENING_VALUE": "vix_open",
            "CH_HIGH_VALUE": "vix_high",
            "CH_LOW_VALUE": "vix_low",
            "CH_CLOSING_VALUE": "vix_close",
        }
        missing = set(colmap.keys()) - set(frame.columns)
        if missing:
            raise IndiaVIXError(f"India VIX response missing columns: {sorted(missing)}")

        out = frame.rename(columns=colmap)[list(colmap.values())].copy()
        out["date"] = pd.to_datetime(out["date"], dayfirst=True, errors="coerce")
        for col in ["vix_open", "vix_high", "vix_low", "vix_close"]:
            out[col] = pd.to_numeric(out[col], errors="coerce")
        out = out.dropna(subset=["date", "vix_close"])
        out["regime"] = out["vix_close"].map(classify_vix_regime)
        out["date"] = out["date"].dt.date
        return out.sort_values("date").reset_index(drop=True)
