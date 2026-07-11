"""Streamlit interface for NSE Swing Screener V1."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import (
    DEFAULT_CAPITAL,
    DEFAULT_MAX_ALLOCATION_PERCENT,
    DEFAULT_PERIOD,
    DEFAULT_RISK_PERCENT,
    DEFAULT_WATCHLIST,
    INDEX_TICKER,
)
from data_provider import download_history, download_many
from screener import RiskSettings, add_indicators, analyze_ticker, market_regime


st.set_page_config(page_title="NSE Swing Screener V1", page_icon="📈", layout="wide")


@st.cache_data(ttl=3600, show_spinner=False)
def cached_download_many(tickers: tuple[str, ...], period: str):
    return download_many(tickers, period)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_download_history(ticker: str, period: str):
    return download_history(ticker, period)


def parse_watchlist(raw: str) -> dict[str, str]:
    symbols = []
    for item in raw.replace("\n", ",").split(","):
        symbol = item.strip().upper()
        if not symbol:
            continue
        if not symbol.endswith(".NS") and not symbol.startswith("^"):
            symbol += ".NS"
        symbols.append(symbol)
    symbols = list(dict.fromkeys(symbols))[:30]
    return {symbol: DEFAULT_WATCHLIST.get(symbol, symbol.removesuffix(".NS")) for symbol in symbols}


def price_chart(data: pd.DataFrame, ticker: str) -> go.Figure:
    d = add_indicators(data).tail(180)
    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=d.index,
            open=d["Open"],
            high=d["High"],
            low=d["Low"],
            close=d["Close"],
            name="Price",
        )
    )
    fig.add_trace(go.Scatter(x=d.index, y=d["EMA20"], name="EMA20", line={"width": 1.3}))
    fig.add_trace(go.Scatter(x=d.index, y=d["EMA50"], name="EMA50", line={"width": 1.3}))
    fig.add_trace(go.Scatter(x=d.index, y=d["EMA200"], name="EMA200", line={"width": 1.3}))
    fig.update_layout(
        title=f"{ticker} — Last 180 sessions",
        height=520,
        xaxis_rangeslider_visible=False,
        yaxis_title="Adjusted price (₹)",
        legend_orientation="h",
        margin={"l": 20, "r": 20, "t": 60, "b": 20},
    )
    return fig


st.title("NSE Swing Screener — Version 1")
st.caption("End-of-day, rule-based scanner for a focused 10–15 stock watchlist. Research tool only; no orders are placed.")

with st.sidebar:
    st.header("Scan settings")
    default_symbols = ", ".join(symbol.removesuffix(".NS") for symbol in DEFAULT_WATCHLIST)
    watchlist_text = st.text_area("NSE symbols", default_symbols, height=180)
    period = st.selectbox("History", ["1y", "2y", "5y"], index=["1y", "2y", "5y"].index(DEFAULT_PERIOD))
    capital = st.number_input("Trading capital (₹)", min_value=10_000.0, value=DEFAULT_CAPITAL, step=50_000.0)
    risk_percent = st.number_input("Risk per trade (%)", min_value=0.10, max_value=2.00, value=DEFAULT_RISK_PERCENT, step=0.10)
    max_allocation = st.number_input(
        "Maximum allocation per stock (%)",
        min_value=1.0,
        max_value=30.0,
        value=DEFAULT_MAX_ALLOCATION_PERCENT,
        step=1.0,
    )
    run_scan = st.button("Run end-of-day scan", type="primary", use_container_width=True)
    st.caption("For a 200-day EMA, use at least 1 year of history; 2 years is preferred.")

watchlist = parse_watchlist(watchlist_text)

if not watchlist:
    st.warning("Enter at least one NSE symbol.")
    st.stop()

if run_scan:
    settings = RiskSettings(
        capital=float(capital),
        risk_percent=float(risk_percent),
        max_allocation_percent=float(max_allocation),
    )

    progress = st.progress(0, text="Downloading Nifty 50 market-regime data...")
    try:
        index_raw = cached_download_history(INDEX_TICKER, period)
        regime = market_regime(index_raw)
    except Exception as exc:
        progress.empty()
        st.error(f"Could not calculate the Nifty market regime: {exc}")
        st.stop()

    progress.progress(20, text="Downloading watchlist data...")
    raw_frames, download_errors = cached_download_many(tuple(watchlist), period)

    rows = []
    analysis_errors: dict[str, str] = {}
    total = max(1, len(watchlist))
    for number, (ticker, company) in enumerate(watchlist.items(), start=1):
        progress.progress(20 + int(75 * number / total), text=f"Analysing {ticker}...")
        if ticker not in raw_frames:
            continue
        try:
            rows.append(analyze_ticker(ticker, company, raw_frames[ticker], settings, regime))
        except Exception as exc:
            analysis_errors[ticker] = str(exc)

    progress.progress(100, text="Scan complete")
    progress.empty()

    if not rows:
        st.error("No symbols could be analysed. Check the internet connection, symbols, and data provider.")
        if download_errors:
            st.json(download_errors)
        st.stop()

    results = pd.DataFrame(rows).sort_values(["Score", "RSI14"], ascending=[False, False]).reset_index(drop=True)
    st.session_state["results"] = results
    st.session_state["raw_frames"] = raw_frames
    st.session_state["regime"] = regime
    st.session_state["errors"] = {**download_errors, **analysis_errors}

if "results" in st.session_state:
    results = st.session_state["results"]
    regime = st.session_state["regime"]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Nifty regime", regime["regime"])
    col2.metric("Nifty close", f"{regime['close']:,.2f}")
    col3.metric("Trade setups", int(results["Status"].isin(["SETUP", "HIGH-QUALITY SETUP"]).sum()))
    col4.metric("Watchlist analysed", len(results))

    if regime["regime"] == "Defensive":
        st.error("Defensive regime: the model blocks new long entries and assigns zero position size.")
    elif regime["regime"] == "Neutral":
        st.warning("Neutral regime: position-risk allowance is reduced by 50%.")
    else:
        st.success("Bullish regime: normal configured risk allowance is active.")

    display_columns = [
        "Ticker",
        "Company",
        "Status",
        "Setup",
        "Score",
        "Close",
        "RSI14",
        "20D Return %",
        "60D Return %",
        "Volume Ratio",
        "From 52W High %",
        "Entry Trigger",
        "Stop",
        "Target 2R",
        "Stop Distance %",
        "Quantity",
        "Rupee Risk",
        "Reason",
    ]

    st.subheader("Ranked results")
    st.dataframe(
        results[display_columns],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
            "Status": st.column_config.TextColumn("Status", width="medium"),
            "Reason": st.column_config.TextColumn("Reason", width="large"),
        },
    )

    csv_buffer = io.StringIO()
    results.to_csv(csv_buffer, index=False)
    st.download_button(
        "Download complete scan as CSV",
        data=csv_buffer.getvalue(),
        file_name=f"swing_scan_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
        mime="text/csv",
    )

    setup_results = results[results["Status"].isin(["SETUP", "HIGH-QUALITY SETUP"])]
    if not setup_results.empty:
        st.subheader("Actionable setup candidates")
        st.dataframe(
            setup_results[["Ticker", "Setup", "Score", "Entry Trigger", "Stop", "Target 2R", "Quantity", "Rupee Risk"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No stock currently passes all setup, score, market-regime, position-size, and maximum-stop-distance rules.")

    st.subheader("Chart inspection")
    selected_ticker = st.selectbox("Select a symbol", results["Ticker"].tolist())
    selected_data = st.session_state["raw_frames"].get(selected_ticker)
    if selected_data is not None:
        st.plotly_chart(price_chart(selected_data, selected_ticker), use_container_width=True)
        selected_row = results.loc[results["Ticker"] == selected_ticker].iloc[0]
        st.write(f"**Screening explanation:** {selected_row['Reason']}")

    errors = st.session_state.get("errors", {})
    if errors:
        with st.expander(f"Symbols not processed ({len(errors)})"):
            st.json(errors)

    with st.expander("How the score works"):
        st.markdown(
            """
- **Trend — 35:** price/EMA alignment and a rising EMA20.
- **Momentum — 25:** 20-day and 60-day returns plus RSI.
- **Liquidity — 10:** average daily traded value.
- **Strength — 15:** proximity to the 52-week high and position above EMA200.
- **Setup — 15:** either a volume-confirmed 20-day breakout or bullish pullback near EMA20.

A trade setup also requires a non-defensive Nifty regime, score of at least 70, valid position size, and stop distance no greater than 8%.
            """
        )

st.divider()
st.caption(
    "Important: This prototype uses third-party research data that may be delayed, incomplete, or adjusted. "
    "Verify all prices with an authorised broker/exchange source. The output is not investment advice and does not guarantee profit."
)
