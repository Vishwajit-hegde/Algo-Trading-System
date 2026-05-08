from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from trading_system.data.auditor import DataQualityAuditor
from trading_system.data.fetcher import SmartAPIDataFetcher
from trading_system.data.storage import DuckDBStorage
from trading_system.models import QualityReport


@dataclass(slots=True)
class IngestionRequest:
    symbol: str
    symboltoken: str
    exchange: str
    interval: str
    from_dt: datetime
    to_dt: datetime


@dataclass(slots=True)
class IngestionResult:
    symbol: str
    rows_fetched: int
    rows_written: int
    excluded: bool
    exclusion_reasons: list[str]
    report: QualityReport | None


def run_symbol_ingestion(
    request: IngestionRequest,
    fetcher: SmartAPIDataFetcher,
    auditor: DataQualityAuditor,
    storage: DuckDBStorage,
    bhavcopy: pd.DataFrame | None = None,
) -> IngestionResult:
    frame = fetcher.get_historical_candles(
        exchange=request.exchange,
        symboltoken=request.symboltoken,
        interval=request.interval,
        from_dt=request.from_dt,
        to_dt=request.to_dt,
    )
    rows_fetched = len(frame)
    if rows_fetched == 0:
        return IngestionResult(
            symbol=request.symbol,
            rows_fetched=0,
            rows_written=0,
            excluded=True,
            exclusion_reasons=["no_data"],
            report=None,
        )

    report = auditor.audit(
        frame,
        symbol=request.symbol,
        interval=request.interval,
        bhavcopy=bhavcopy,
    )
    if report.excluded:
        return IngestionResult(
            symbol=request.symbol,
            rows_fetched=rows_fetched,
            rows_written=0,
            excluded=True,
            exclusion_reasons=report.exclusion_reasons,
            report=report,
        )

    write_df = frame.copy()
    write_df["symbol"] = request.symbol
    write_df["interval"] = request.interval
    write_df["date"] = write_df["ts"].dt.date
    write_df["time"] = write_df["ts"].dt.time
    write_df["is_circuit_candle"] = False
    write_df["data_quality_flag"] = "OK"
    written = storage.write_prices(write_df)
    return IngestionResult(
        symbol=request.symbol,
        rows_fetched=rows_fetched,
        rows_written=written,
        excluded=False,
        exclusion_reasons=[],
        report=report,
    )
