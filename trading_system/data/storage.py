from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd


@dataclass(slots=True)
class StoragePaths:
    market_data_db: Path
    oos_data_db: Path


class OOSAccessError(PermissionError):
    pass


class DuckDBStorage:
    def __init__(self, paths: StoragePaths) -> None:
        self.paths = paths
        self.paths.market_data_db.parent.mkdir(parents=True, exist_ok=True)
        self.paths.oos_data_db.parent.mkdir(parents=True, exist_ok=True)

    def init_schema(self) -> None:
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS prices (
                    symbol VARCHAR NOT NULL,
                    interval VARCHAR NOT NULL,
                    ts TIMESTAMP NOT NULL,
                    date DATE NOT NULL,
                    time TIME NOT NULL,
                    open DOUBLE NOT NULL,
                    high DOUBLE NOT NULL,
                    low DOUBLE NOT NULL,
                    close DOUBLE NOT NULL,
                    volume BIGINT NOT NULL,
                    is_circuit_candle BOOLEAN DEFAULT FALSE,
                    data_quality_flag VARCHAR DEFAULT 'OK',
                    PRIMARY KEY (symbol, interval, ts)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_bhavcopy (
                    symbol VARCHAR NOT NULL,
                    date DATE NOT NULL,
                    open DOUBLE,
                    high DOUBLE,
                    low DOUBLE,
                    official_close DOUBLE,
                    volume BIGINT,
                    delivery_volume BIGINT,
                    upper_circuit DOUBLE,
                    lower_circuit DOUBLE,
                    asm_flag BOOLEAN DEFAULT FALSE,
                    gsm_flag BOOLEAN DEFAULT FALSE,
                    PRIMARY KEY (symbol, date)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS india_vix (
                    date DATE PRIMARY KEY,
                    vix_open DOUBLE,
                    vix_high DOUBLE,
                    vix_low DOUBLE,
                    vix_close DOUBLE,
                    regime VARCHAR
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS date_tags (
                    date DATE PRIMARY KEY,
                    is_trading_day BOOLEAN,
                    is_fo_weekly_expiry BOOLEAN DEFAULT FALSE,
                    is_fo_monthly_expiry BOOLEAN DEFAULT FALSE,
                    is_rbi_mpc_day BOOLEAN DEFAULT FALSE,
                    is_budget_day BOOLEAN DEFAULT FALSE,
                    is_election_result_day BOOLEAN DEFAULT FALSE,
                    market_regime VARCHAR DEFAULT 'normal'
                )
                """
            )

    def write_prices(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0

        required = {
            "symbol",
            "interval",
            "ts",
            "date",
            "time",
            "open",
            "high",
            "low",
            "close",
            "volume",
        }
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")

        frame = df.copy()
        frame["ts"] = pd.to_datetime(frame["ts"])
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
        if "is_circuit_candle" not in frame.columns:
            frame["is_circuit_candle"] = False
        if "data_quality_flag" not in frame.columns:
            frame["data_quality_flag"] = "OK"

        with duckdb.connect(str(self.paths.market_data_db)) as con:
            con.register("input_prices", frame)
            con.execute(
                """
                INSERT OR REPLACE INTO prices
                SELECT
                    symbol,
                    interval,
                    ts,
                    date,
                    time,
                    open,
                    high,
                    low,
                    close,
                    volume,
                    is_circuit_candle,
                    data_quality_flag
                FROM input_prices
                """
            )
            return len(frame)

    def read_prices(
        self,
        symbol: str,
        interval: str,
        start_ts: pd.Timestamp | None = None,
        end_ts: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        where = ["symbol = ?", "interval = ?"]
        params: list[object] = [symbol, interval]

        if start_ts is not None:
            where.append("ts >= ?")
            params.append(pd.Timestamp(start_ts).to_pydatetime())
        if end_ts is not None:
            where.append("ts <= ?")
            params.append(pd.Timestamp(end_ts).to_pydatetime())

        query = (
            "SELECT * FROM prices WHERE "
            + " AND ".join(where)
            + " ORDER BY ts ASC"
        )
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            return con.execute(query, params).fetchdf()

    def read_price_coverage(
        self,
        symbol: str,
        interval: str,
        start_ts: pd.Timestamp | None = None,
        end_ts: pd.Timestamp | None = None,
    ) -> tuple[pd.Timestamp | None, pd.Timestamp | None, int]:
        where = ["symbol = ?", "interval = ?"]
        params: list[object] = [symbol, interval]

        if start_ts is not None:
            where.append("ts >= ?")
            params.append(pd.Timestamp(start_ts).to_pydatetime())
        if end_ts is not None:
            where.append("ts <= ?")
            params.append(pd.Timestamp(end_ts).to_pydatetime())

        where_sql = " AND ".join(where)
        count_query = "SELECT COUNT(*) AS row_count FROM prices WHERE " + where_sql
        minmax_query = "SELECT MIN(ts) AS min_ts, MAX(ts) AS max_ts FROM prices WHERE " + where_sql
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            row_count_raw = con.execute(count_query, params).fetchone()

            if row_count_raw is None:
                return None, None, 0
            row_count = int(row_count_raw[0] or 0)
            if row_count == 0:
                return None, None, 0

            minmax_row = con.execute(minmax_query, params).fetchone()
        if minmax_row is None:
            return None, None, row_count
        min_ts, max_ts = minmax_row
        if row_count == 0:
            return None, None, 0
        return pd.Timestamp(min_ts), pd.Timestamp(max_ts), int(row_count)

    def read_oos_table(self, table_name: str, explicit_confirm: bool = False) -> pd.DataFrame:
        if not explicit_confirm:
            raise OOSAccessError(
                "OOS access blocked. Pass explicit_confirm=True to read from OOS store."
            )
        with duckdb.connect(str(self.paths.oos_data_db), read_only=True) as con:
            return con.execute(f"SELECT * FROM {table_name}").fetchdf()

    def write_daily_bhavcopy(self, df: pd.DataFrame, trade_date: pd.Timestamp) -> int:
        if df.empty:
            return 0
        required = {
            "symbol",
            "open",
            "high",
            "low",
            "official_close",
            "volume",
            "delivery_volume",
        }
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")

        frame = df.copy()
        frame["date"] = pd.Timestamp(trade_date).date()
        if "upper_circuit" not in frame.columns:
            frame["upper_circuit"] = None
        if "lower_circuit" not in frame.columns:
            frame["lower_circuit"] = None
        if "asm_flag" not in frame.columns:
            frame["asm_flag"] = False
        if "gsm_flag" not in frame.columns:
            frame["gsm_flag"] = False

        with duckdb.connect(str(self.paths.market_data_db)) as con:
            con.register("input_bhavcopy", frame)
            con.execute(
                """
                INSERT OR REPLACE INTO daily_bhavcopy
                SELECT
                    symbol,
                    date,
                    open,
                    high,
                    low,
                    official_close,
                    volume,
                    delivery_volume,
                    upper_circuit,
                    lower_circuit,
                    asm_flag,
                    gsm_flag
                FROM input_bhavcopy
                """
            )
        return len(frame)

    def read_daily_bhavcopy(self, trade_date: pd.Timestamp) -> pd.DataFrame:
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            return con.execute(
                "SELECT * FROM daily_bhavcopy WHERE date = ? ORDER BY symbol ASC",
                [pd.Timestamp(trade_date).date()],
            ).fetchdf()

    def write_india_vix(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        required = {"date", "vix_open", "vix_high", "vix_low", "vix_close", "regime"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")

        frame = df.copy()
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            con.register("input_vix", frame)
            con.execute(
                """
                INSERT OR REPLACE INTO india_vix
                SELECT date, vix_open, vix_high, vix_low, vix_close, regime
                FROM input_vix
                """
            )
        return len(frame)

    def read_india_vix(self, start_date: pd.Timestamp | None = None) -> pd.DataFrame:
        query = "SELECT * FROM india_vix"
        params: list[object] = []
        if start_date is not None:
            query += " WHERE date >= ?"
            params.append(pd.Timestamp(start_date).date())
        query += " ORDER BY date ASC"
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            return con.execute(query, params).fetchdf()

    def write_date_tags(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        required = {
            "date",
            "is_trading_day",
            "is_fo_weekly_expiry",
            "is_fo_monthly_expiry",
            "is_rbi_mpc_day",
            "is_budget_day",
            "is_election_result_day",
            "market_regime",
        }
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")

        frame = df.copy()
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            con.register("input_tags", frame)
            con.execute(
                """
                INSERT OR REPLACE INTO date_tags
                SELECT
                    date,
                    is_trading_day,
                    is_fo_weekly_expiry,
                    is_fo_monthly_expiry,
                    is_rbi_mpc_day,
                    is_budget_day,
                    is_election_result_day,
                    market_regime
                FROM input_tags
                """
            )
        return len(frame)

    def read_date_tags(self) -> pd.DataFrame:
        with duckdb.connect(str(self.paths.market_data_db)) as con:
            return con.execute("SELECT * FROM date_tags ORDER BY date ASC").fetchdf()
