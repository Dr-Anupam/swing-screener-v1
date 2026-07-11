"""Command-line runner for the NSE Swing Screener V1."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from config import DEFAULT_WATCHLIST, INDEX_TICKER
from data_provider import download_history, download_many
from screener import RiskSettings, analyze_ticker, market_regime


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run an end-of-day NSE swing scan.")
    parser.add_argument("--tickers", nargs="*", default=list(DEFAULT_WATCHLIST), help="NSE symbols, with or without .NS")
    parser.add_argument("--period", default="2y", choices=["1y", "2y", "5y"])
    parser.add_argument("--capital", type=float, default=1_000_000)
    parser.add_argument("--risk", type=float, default=0.5, help="Risk per trade in percent")
    parser.add_argument("--max-allocation", type=float, default=15.0, help="Maximum stock allocation in percent")
    parser.add_argument("--output", default="swing_scan.csv")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    tickers = []
    for symbol in args.tickers:
        symbol = symbol.upper().strip()
        if not symbol.endswith(".NS"):
            symbol += ".NS"
        tickers.append(symbol)

    settings = RiskSettings(args.capital, args.risk, args.max_allocation)
    regime = market_regime(download_history(INDEX_TICKER, args.period))
    frames, errors = download_many(tickers, args.period)

    rows = []
    for ticker in tickers:
        if ticker not in frames:
            continue
        company = DEFAULT_WATCHLIST.get(ticker, ticker.removesuffix(".NS"))
        try:
            rows.append(analyze_ticker(ticker, company, frames[ticker], settings, regime))
        except Exception as exc:
            errors[ticker] = str(exc)

    if not rows:
        print("No stocks could be analysed.")
        for ticker, message in errors.items():
            print(f"  {ticker}: {message}")
        return 1

    results = pd.DataFrame(rows).sort_values("Score", ascending=False)
    output_path = Path(args.output)
    results.to_csv(output_path, index=False)
    print(f"Market regime: {regime['regime']}")
    print(results[["Ticker", "Status", "Setup", "Score", "Entry Trigger", "Stop", "Target 2R", "Quantity"]].to_string(index=False))
    print(f"\nSaved: {output_path.resolve()}")
    if errors:
        print(f"Warnings: {errors}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
