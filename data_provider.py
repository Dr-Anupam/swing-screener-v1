"""Market-data retrieval with clear error handling.

Yahoo/yfinance data is suitable for research and prototyping, not guaranteed
for exchange-grade live execution. Replace this provider with your authorised
broker or market-data feed before any production use.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterable

import pandas as pd
import yfinance as yf


def download_history(ticker: str, period: str = "2y") -> pd.DataFrame:
    frame = yf.download(
        ticker,
        period=period,
        interval="1d",
        auto_adjust=True,
        progress=False,
        threads=False,
        timeout=20,
    )
    if frame is None or frame.empty:
        raise RuntimeError("No data returned")
    return frame


def download_many(tickers: Iterable[str], period: str = "2y", workers: int = 5) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    data: dict[str, pd.DataFrame] = {}
    errors: dict[str, str] = {}
    symbols = list(dict.fromkeys(tickers))

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(symbols)))) as pool:
        futures = {pool.submit(download_history, symbol, period): symbol for symbol in symbols}
        for future in as_completed(futures):
            symbol = futures[future]
            try:
                data[symbol] = future.result()
            except Exception as exc:  # provider/network errors must not crash the whole scan
                errors[symbol] = str(exc)
    return data, errors
