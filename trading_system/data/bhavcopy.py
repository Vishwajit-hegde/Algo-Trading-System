from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from zipfile import ZipFile

import pandas as pd
import requests


class BhavcopyError(RuntimeError):
    pass


class NSEBhavcopyClient:
    """
    NSE equity bhavcopy downloader.
    """

    BASE_URL = "https://nsearchives.nseindia.com/content/cm"
    LEGACY_BASE_URL = "https://archives.nseindia.com/content/historical/EQUITIES"
    ARCHIVE_PR_BASE_URL = "https://nsearchives.nseindia.com/archives/equity/bhavcopy/pr"
    UDIFF_CUTOFF = date(2024, 7, 8)

    def __init__(self, timeout_seconds: int = 30) -> None:
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()
        self._session_warmed = False
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/zip,application/octet-stream,*/*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.nseindia.com/",
                "Connection": "keep-alive",
            }
        )

    @staticmethod
    def build_udiff_url(trade_date: date) -> str:
        stamp = trade_date.strftime("%Y%m%d")
        return f"{NSEBhavcopyClient.BASE_URL}/BhavCopy_NSE_CM_0_0_0_{stamp}_F_0000.csv.zip"

    @staticmethod
    def build_legacy_url(trade_date: date) -> str:
        yyyy = trade_date.strftime("%Y")
        mon = trade_date.strftime("%b").upper()
        dd = trade_date.strftime("%d")
        fname = f"cm{dd}{mon}{yyyy}bhav.csv.zip"
        return f"{NSEBhavcopyClient.LEGACY_BASE_URL}/{yyyy}/{mon}/{fname}"

    @staticmethod
    def build_url(trade_date: date) -> str:
        # Keep a stable public helper while internally selecting format by cutoff.
        if trade_date >= NSEBhavcopyClient.UDIFF_CUTOFF:
            return NSEBhavcopyClient.build_udiff_url(trade_date)
        return NSEBhavcopyClient.build_legacy_url(trade_date)

    @staticmethod
    def build_archive_pr_url(trade_date: date) -> str:
        stamp = trade_date.strftime("%d%m%y")
        return f"{NSEBhavcopyClient.ARCHIVE_PR_BASE_URL}/PR{stamp}.zip"

    @staticmethod
    def build_candidate_urls(trade_date: date) -> list[str]:
        return [
            NSEBhavcopyClient.build_url(trade_date),
            NSEBhavcopyClient.build_archive_pr_url(trade_date),
        ]

    def _warm_session(self) -> None:
        if self._session_warmed:
            return
        # NSE often requires a warm-up page hit for cookies before archive downloads.
        self.session.get("https://www.nseindia.com/", timeout=self.timeout_seconds)
        self._session_warmed = True

    def download(self, trade_date: date) -> bytes:
        self._warm_session()
        attempts: list[str] = []
        for url in self.build_candidate_urls(trade_date):
            resp = self.session.get(url, timeout=self.timeout_seconds)
            if resp.status_code in (401, 403):
                # Refresh cookies once and retry.
                self._session_warmed = False
                self._warm_session()
                resp = self.session.get(url, timeout=self.timeout_seconds)
            if resp.status_code == 200:
                return resp.content
            snippet = (resp.text or "")[:120].replace("\n", " ").strip()
            attempts.append(f"{url} -> {resp.status_code} {snippet}")
        raise BhavcopyError(
            f"Failed to download bhavcopy for {trade_date}. Attempts: {' | '.join(attempts)}"
        )

    def parse_zip_bytes(self, content: bytes) -> pd.DataFrame:
        try:
            with ZipFile(BytesIO(content)) as zf:
                csv_names = [name for name in zf.namelist() if name.lower().endswith(".csv")]
                if not csv_names:
                    raise BhavcopyError("No CSV file in bhavcopy zip")
                with zf.open(csv_names[0]) as csv_file:
                    raw = pd.read_csv(csv_file)
        except Exception as exc:
            if isinstance(exc, BhavcopyError):
                raise
            raise BhavcopyError("Invalid bhavcopy zip content") from exc

        return self._normalize(raw)

    def fetch(self, trade_date: date) -> pd.DataFrame:
        content = self.download(trade_date)
        return self.parse_zip_bytes(content)

    def _normalize(self, raw: pd.DataFrame) -> pd.DataFrame:
        norm_cols = {str(c).strip().upper(): c for c in raw.columns}

        def pick(options: list[str], required: bool = True) -> str | None:
            for name in options:
                key = name.strip().upper()
                if key in norm_cols:
                    return norm_cols[key]
            if required:
                raise BhavcopyError(f"Bhavcopy missing expected columns: {options}")
            return None

        symbol_col = pick(["SYMBOL", "SYMBL", "TCKRSYMB"])
        open_col = pick(["OPEN_PRICE", "OPEN", "OPNPRIC"])
        high_col = pick(["HIGH_PRICE", "HIGH", "HGHPRIC"])
        low_col = pick(["LOW_PRICE", "LOW", "LWPRIC"])
        close_col = pick(["CLOSE_PRICE", "CLOSE", "LAST", "CLSPRIC", "LASTPRIC"])
        volume_col = pick(["TTL_TRD_QNTY", "TOTTRDQTY", "VOLUME", "TTLTRADGVOL"])
        delivery_col = pick(["DELIV_QTY", "DELIVERY_QTY"], required=False)
        series_col = pick(["SERIES", "SCTYSRS"], required=False)

        out = pd.DataFrame(
            {
                "symbol": raw[symbol_col],
                "open": raw[open_col],
                "high": raw[high_col],
                "low": raw[low_col],
                "official_close": raw[close_col],
                "volume": raw[volume_col],
                "delivery_volume": raw[delivery_col] if delivery_col else 0,
            }
        )
        for c in ["open", "high", "low", "official_close"]:
            out[c] = pd.to_numeric(out[c], errors="coerce")
        for c in ["volume", "delivery_volume"]:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0).astype("int64")
        out["symbol"] = out["symbol"].astype(str).str.strip()
        if series_col is not None:
            series = raw[series_col].astype(str).str.strip().str.upper()
            out = out.assign(_series=series)
            # Prefer the main EQ row when multiple series share a symbol.
            if out["_series"].eq("EQ").any():
                out = out[out["_series"] == "EQ"]
            out = out.drop(columns=["_series"])
        out = out.drop_duplicates(subset=["symbol"], keep="last")
        return out


def parse_trade_date(value: str) -> date:
    """
    Accepts YYYY-MM-DD and returns date.
    """
    return datetime.strptime(value, "%Y-%m-%d").date()
