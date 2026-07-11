# NSE Swing Screener — Version 1

A transparent, end-of-day stock screener for a focused list of 10–15 NSE companies. It downloads daily OHLCV data, evaluates the Nifty 50 market regime, calculates trend and momentum indicators, detects two swing setups, ranks stocks, and estimates risk-based position size.

## What Version 1 does

- Tracks a default 15-stock NSE watchlist; you can edit it in the app.
- Calculates EMA20, EMA50, EMA200, RSI14, ATR14, 20/60-day returns, volume ratio, liquidity, and distance from the 52-week high.
- Detects:
  - **20-day breakout** with volume confirmation.
  - **Bullish pullback** near a rising EMA20.
- Classifies the Nifty regime as Bullish, Neutral, or Defensive.
- Produces a score from 0 to 100.
- Calculates an entry trigger, structural/ATR stop, 2R target, quantity, position value, and rupee risk.
- Exports the full scan to CSV.
- Does **not** place orders.

## Windows installation

1. Install Python 3.11 or newer.
2. Extract this folder.
3. Open Command Prompt in the extracted folder.
4. Create a virtual environment:

```bat
python -m venv .venv
```

5. Activate it:

```bat
.venv\Scripts\activate
```

6. Install packages:

```bat
python -m pip install --upgrade pip
pip install -r requirements.txt
```

7. Start the dashboard:

```bat
streamlit run app.py
```

Your browser should open the local dashboard automatically.

## Command-line alternative

```bat
python run_screener.py --capital 1000000 --risk 0.5 --output my_scan.csv
```

Custom watchlist example:

```bat
python run_screener.py --tickers RELIANCE TCS INFY LT ITC --capital 500000
```

## Default scoring

| Component | Maximum |
|---|---:|
| Trend | 35 |
| Momentum | 25 |
| Liquidity | 10 |
| Strength | 15 |
| Setup | 15 |
| **Total** | **100** |

A candidate becomes a `SETUP` only when all of the following are satisfied:

- Nifty regime is not Defensive.
- A breakout or EMA20 pullback is present.
- Total score is at least 70.
- Risk-based quantity is greater than zero.
- Initial stop distance is no more than 8%.

## Risk controls

Default values:

- Risk per trade: **0.50% of capital**.
- Maximum allocation per stock: **15% of capital**.
- Neutral Nifty regime: risk allowance reduced by 50%.
- Defensive Nifty regime: no new long position size.
- Target displayed at 2 times initial risk.

These are editable inputs, not recommendations.

## Testing

```bat
pytest -q
```

The tests use synthetic data and do not require internet access.

## Data warning

The prototype uses `yfinance`, an unaffiliated research-data library. Its data can be delayed, incomplete, unavailable, or adjusted. It is not an exchange-grade execution feed. Verify every signal, price, corporate action, and order with an authorised broker or exchange source.

## Important limitation

This is a technical and liquidity screener. “Strong company” in Version 1 means a liquid company in a manually curated watchlist showing relative price strength. It does **not** yet validate quarterly fundamentals, governance, results dates, news, or sector concentration. Those belong in later versions.

## Planned Version 2

- Broker-authorised data provider.
- Fundamental quality filter.
- Results and corporate-event calendar.
- Sector limits.
- Backtesting and trading journal.
- Telegram/email alerts.
