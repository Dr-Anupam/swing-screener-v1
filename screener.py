"""Core calculations for an end-of-day swing-trading stock screener.

The module deliberately uses deterministic rules. It does not predict future
prices and does not place orders.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = {"Open", "High", "Low", "Close", "Volume"}


@dataclass(frozen=True)
class RiskSettings:
    capital: float = 1_000_000.0
    risk_percent: float = 0.50
    max_allocation_percent: float = 15.0
    reward_risk: float = 2.0

    def validate(self) -> None:
        if self.capital <= 0:
            raise ValueError("Capital must be greater than zero.")
        if not 0 < self.risk_percent <= 5:
            raise ValueError("Risk per trade must be between 0 and 5 percent.")
        if not 0 < self.max_allocation_percent <= 100:
            raise ValueError("Maximum allocation must be between 0 and 100 percent.")
        if self.reward_risk <= 0:
            raise ValueError("Reward/risk multiple must be positive.")


def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Return a clean OHLCV frame with a DatetimeIndex and numeric columns."""
    if df is None or df.empty:
        raise ValueError("No price data received.")

    data = df.copy()

    # yfinance can return a MultiIndex even for a single ticker.
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    missing = REQUIRED_COLUMNS.difference(data.columns)
    if missing:
        raise ValueError(f"Missing OHLCV columns: {sorted(missing)}")

    data = data[["Open", "High", "Low", "Close", "Volume"]].copy()
    for col in data.columns:
        data[col] = pd.to_numeric(data[col], errors="coerce")

    data = data.replace([np.inf, -np.inf], np.nan).dropna(subset=["High", "Low", "Close", "Volume"])
    data = data[~data.index.duplicated(keep="last")].sort_index()

    if len(data) < 220:
        raise ValueError(f"At least 220 daily observations are required; received {len(data)}.")

    return data


def calculate_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = losses.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(100).clip(0, 100)


def calculate_atr(data: pd.DataFrame, period: int = 14) -> pd.Series:
    previous_close = data["Close"].shift(1)
    true_range = pd.concat(
        [
            data["High"] - data["Low"],
            (data["High"] - previous_close).abs(),
            (data["Low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    data = normalize_ohlcv(df)
    close = data["Close"]

    data["EMA20"] = close.ewm(span=20, adjust=False).mean()
    data["EMA50"] = close.ewm(span=50, adjust=False).mean()
    data["EMA200"] = close.ewm(span=200, adjust=False).mean()
    data["RSI14"] = calculate_rsi(close, 14)
    data["ATR14"] = calculate_atr(data, 14)
    data["AVG_VOLUME20"] = data["Volume"].rolling(20).mean()
    data["AVG_VALUE20"] = (close * data["Volume"]).rolling(20).mean()
    data["HIGH20_PREV"] = data["High"].shift(1).rolling(20).max()
    data["LOW10"] = data["Low"].rolling(10).min()
    data["HIGH52W"] = data["High"].rolling(252, min_periods=200).max()
    data["RET20"] = close.pct_change(20)
    data["RET60"] = close.pct_change(60)
    data["VOL_RATIO"] = data["Volume"] / data["AVG_VOLUME20"]
    data["DIST_EMA20"] = close / data["EMA20"] - 1
    data["DIST_52W_HIGH"] = close / data["HIGH52W"] - 1
    data["EMA20_RISING"] = data["EMA20"] > data["EMA20"].shift(5)
    return data


def detect_setup(data: pd.DataFrame) -> tuple[str, int, str]:
    """Return setup name, setup score, and a concise reason."""
    last = data.iloc[-1]
    trend_ok = bool(last["Close"] > last["EMA50"] > last["EMA200"] and last["EMA20_RISING"])

    breakout = bool(
        trend_ok
        and last["Close"] > last["HIGH20_PREV"]
        and last["VOL_RATIO"] >= 1.30
        and last["RSI14"] <= 75
    )
    pullback = bool(
        trend_ok
        and -0.025 <= last["DIST_EMA20"] <= 0.035
        and 45 <= last["RSI14"] <= 65
        and last["Close"] > last["Open"]
    )

    if breakout:
        return "Breakout", 15, "20-day resistance break with volume confirmation"
    if pullback:
        return "EMA20 pullback", 13, "Bullish close near a rising 20-day EMA"
    if trend_ok:
        return "Trend watch", 6, "Uptrend intact, but no fresh entry setup"
    return "No setup", 0, "Trend requirements are not satisfied"


def score_stock(data: pd.DataFrame) -> tuple[int, dict[str, int], list[str]]:
    last = data.iloc[-1]
    breakdown = {"Trend": 0, "Momentum": 0, "Liquidity": 0, "Strength": 0, "Setup": 0}
    reasons: list[str] = []

    # Trend: 35 points
    if last["Close"] > last["EMA20"]:
        breakdown["Trend"] += 7
        reasons.append("Close above EMA20")
    if last["EMA20"] > last["EMA50"]:
        breakdown["Trend"] += 8
        reasons.append("EMA20 above EMA50")
    if last["EMA50"] > last["EMA200"]:
        breakdown["Trend"] += 15
        reasons.append("EMA50 above EMA200")
    if bool(last["EMA20_RISING"]):
        breakdown["Trend"] += 5
        reasons.append("EMA20 rising")

    # Momentum: 25 points
    if last["RET20"] > 0:
        breakdown["Momentum"] += 5
    if last["RET20"] >= 0.05:
        breakdown["Momentum"] += 5
    if last["RET60"] > 0:
        breakdown["Momentum"] += 5
    if last["RET60"] >= 0.10:
        breakdown["Momentum"] += 5
    if 50 <= last["RSI14"] <= 70:
        breakdown["Momentum"] += 5
        reasons.append("RSI in constructive zone")
    elif 45 <= last["RSI14"] <= 75:
        breakdown["Momentum"] += 3

    # Liquidity: 10 points; rupee traded-value thresholds are approximate.
    avg_value = float(last["AVG_VALUE20"])
    if avg_value >= 200_000_000:  # ₹20 crore
        breakdown["Liquidity"] = 10
        reasons.append("High traded-value liquidity")
    elif avg_value >= 50_000_000:  # ₹5 crore
        breakdown["Liquidity"] = 6
    elif avg_value >= 10_000_000:
        breakdown["Liquidity"] = 3

    # Strength: 15 points
    distance = float(last["DIST_52W_HIGH"])
    if distance >= -0.10:
        breakdown["Strength"] += 10
        reasons.append("Within 10% of 52-week high")
    elif distance >= -0.20:
        breakdown["Strength"] += 6
    elif distance >= -0.30:
        breakdown["Strength"] += 3

    if last["Close"] > last["EMA200"]:
        breakdown["Strength"] += 5

    setup, setup_score, setup_reason = detect_setup(data)
    breakdown["Setup"] = setup_score
    if setup_score:
        reasons.append(setup_reason)

    total = int(min(100, sum(breakdown.values())))
    return total, breakdown, reasons


def market_regime(index_data: pd.DataFrame) -> dict[str, Any]:
    data = add_indicators(index_data)
    last = data.iloc[-1]
    if last["Close"] > last["EMA50"] > last["EMA200"]:
        regime = "Bullish"
        multiplier = 1.0
    elif last["Close"] > last["EMA200"]:
        regime = "Neutral"
        multiplier = 0.5
    else:
        regime = "Defensive"
        multiplier = 0.0
    return {
        "regime": regime,
        "risk_multiplier": multiplier,
        "close": float(last["Close"]),
        "ema50": float(last["EMA50"]),
        "ema200": float(last["EMA200"]),
        "as_of": data.index[-1],
    }


def calculate_trade_plan(data: pd.DataFrame, settings: RiskSettings, regime_multiplier: float = 1.0) -> dict[str, Any]:
    settings.validate()
    last = data.iloc[-1]

    entry = float(max(last["High"] * 1.001, last["Close"]))
    atr_stop = entry - 1.5 * float(last["ATR14"])
    structure_stop = float(last["LOW10"]) * 0.997
    stop = min(atr_stop, structure_stop)
    risk_per_share = entry - stop
    stop_percent = risk_per_share / entry * 100 if entry else np.nan

    if not np.isfinite(risk_per_share) or risk_per_share <= 0:
        return {"entry": np.nan, "stop": np.nan, "target": np.nan, "quantity": 0, "stop_percent": np.nan}

    allowed_risk = settings.capital * (settings.risk_percent / 100) * regime_multiplier
    risk_quantity = int(allowed_risk // risk_per_share)
    max_position_value = settings.capital * settings.max_allocation_percent / 100
    allocation_quantity = int(max_position_value // entry)
    quantity = max(0, min(risk_quantity, allocation_quantity))
    target = entry + settings.reward_risk * risk_per_share

    return {
        "entry": entry,
        "stop": stop,
        "target": target,
        "quantity": quantity,
        "position_value": quantity * entry,
        "rupee_risk": quantity * risk_per_share,
        "stop_percent": stop_percent,
    }


def analyze_ticker(
    ticker: str,
    company: str,
    raw_data: pd.DataFrame,
    settings: RiskSettings,
    regime: dict[str, Any],
) -> dict[str, Any]:
    data = add_indicators(raw_data)
    last = data.iloc[-1]
    score, breakdown, reasons = score_stock(data)
    setup, _, setup_reason = detect_setup(data)
    plan = calculate_trade_plan(data, settings, float(regime["risk_multiplier"]))

    trade_allowed = (
        regime["regime"] != "Defensive"
        and setup in {"Breakout", "EMA20 pullback"}
        and score >= 70
        and plan["quantity"] > 0
        and plan["stop_percent"] <= 8.0
    )

    if trade_allowed and score >= 80:
        status = "HIGH-QUALITY SETUP"
    elif trade_allowed:
        status = "SETUP"
    elif setup == "Trend watch" or score >= 60:
        status = "WATCH"
    else:
        status = "NO TRADE"

    return {
        "Ticker": ticker,
        "Company": company,
        "As of": pd.Timestamp(data.index[-1]).date().isoformat(),
        "Status": status,
        "Setup": setup,
        "Score": score,
        "Close": round(float(last["Close"]), 2),
        "EMA20": round(float(last["EMA20"]), 2),
        "EMA50": round(float(last["EMA50"]), 2),
        "EMA200": round(float(last["EMA200"]), 2),
        "RSI14": round(float(last["RSI14"]), 1),
        "20D Return %": round(float(last["RET20"] * 100), 2),
        "60D Return %": round(float(last["RET60"] * 100), 2),
        "Volume Ratio": round(float(last["VOL_RATIO"]), 2),
        "From 52W High %": round(float(last["DIST_52W_HIGH"] * 100), 2),
        "Entry Trigger": round(float(plan["entry"]), 2) if np.isfinite(plan["entry"]) else np.nan,
        "Stop": round(float(plan["stop"]), 2) if np.isfinite(plan["stop"]) else np.nan,
        "Target 2R": round(float(plan["target"]), 2) if np.isfinite(plan["target"]) else np.nan,
        "Stop Distance %": round(float(plan["stop_percent"]), 2) if np.isfinite(plan["stop_percent"]) else np.nan,
        "Quantity": int(plan["quantity"]),
        "Position Value": round(float(plan.get("position_value", 0)), 2),
        "Rupee Risk": round(float(plan.get("rupee_risk", 0)), 2),
        "Trend Score": breakdown["Trend"],
        "Momentum Score": breakdown["Momentum"],
        "Liquidity Score": breakdown["Liquidity"],
        "Strength Score": breakdown["Strength"],
        "Setup Score": breakdown["Setup"],
        "Reason": "; ".join(reasons[:6]) if reasons else setup_reason,
    }
