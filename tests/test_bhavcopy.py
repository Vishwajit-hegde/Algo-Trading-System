from datetime import date
from io import BytesIO
from zipfile import ZipFile

import pandas as pd

from trading_system.data.bhavcopy import NSEBhavcopyClient, parse_trade_date


def _make_zip_bytes(csv_text: str) -> bytes:
    bio = BytesIO()
    with ZipFile(bio, "w") as zf:
        zf.writestr("sample.csv", csv_text)
    return bio.getvalue()


def test_build_url_udiff() -> None:
    url = NSEBhavcopyClient.build_url(date(2026, 1, 15))
    assert "20260115" in url
    assert url.endswith(".csv.zip")


def test_build_url_legacy() -> None:
    url = NSEBhavcopyClient.build_url(date(2024, 7, 5))
    assert "cm05JUL2024bhav.csv.zip" in url
    assert url.endswith(".csv.zip")


def test_build_archive_pr_url() -> None:
    url = NSEBhavcopyClient.build_archive_pr_url(date(2026, 5, 5))
    assert url.endswith("/PR050526.zip")


def test_parse_zip_bytes_normalizes_columns() -> None:
    csv = """SYMBOL,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_QTY
RELIANCE,100,110,95,108,12345,5678
"""
    content = _make_zip_bytes(csv)
    client = NSEBhavcopyClient()
    df = client.parse_zip_bytes(content)

    assert list(df.columns) == [
        "symbol",
        "open",
        "high",
        "low",
        "official_close",
        "volume",
        "delivery_volume",
    ]
    assert df.iloc[0]["symbol"] == "RELIANCE"
    assert int(df.iloc[0]["volume"]) == 12345


def test_parse_zip_bytes_archive_style_columns() -> None:
    csv = """SYMBOL,OPEN,HIGH,LOW,CLOSE,TOTTRDQTY
RELIANCE,100,110,95,108,12345
"""
    content = _make_zip_bytes(csv)
    client = NSEBhavcopyClient()
    df = client.parse_zip_bytes(content)

    assert df.iloc[0]["symbol"] == "RELIANCE"
    assert int(df.iloc[0]["volume"]) == 12345
    assert int(df.iloc[0]["delivery_volume"]) == 0


def test_parse_zip_bytes_udiff_columns() -> None:
    csv = """TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,LastPric,TtlTradgVol
2025-05-05,RELIANCE,EQ,100,110,95,108,108,12345
2025-05-05,RELIANCE,BE,101,111,96,109,109,234
"""
    content = _make_zip_bytes(csv)
    client = NSEBhavcopyClient()
    df = client.parse_zip_bytes(content)

    assert len(df) == 1
    assert df.iloc[0]["symbol"] == "RELIANCE"
    assert int(df.iloc[0]["volume"]) == 12345
    assert int(df.iloc[0]["delivery_volume"]) == 0


def test_parse_trade_date() -> None:
    assert parse_trade_date("2026-01-15") == date(2026, 1, 15)
