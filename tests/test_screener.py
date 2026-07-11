import numpy as np
import pandas as pd

from screener import RiskSettings, add_indicators, calculate_trade_plan, score_stock


def synthetic_uptrend(rows: int = 320) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-01", periods=rows)
    trend = np.linspace(100, 180, rows)
    wave = np.sin(np.arange(rows) / 8) * 1.5
    close = trend + wave
    return pd.DataFrame(
        {
            "Open": close - 0.4,
            "High": close + 1.2,
            "Low": close - 1.1,
            "Close": close,
            "Volume": np.full(rows, 2_000_000),
        },
        index=dates,
    )


def test_indicators_are_created():
    data = add_indicators(synthetic_uptrend())
    for column in ["EMA20", "EMA50", "EMA200", "RSI14", "ATR14", "HIGH52W"]:
        assert column in data.columns
        assert np.isfinite(data[column].iloc[-1])


def test_score_is_bounded():
    score, breakdown, reasons = score_stock(add_indicators(synthetic_uptrend()))
    assert 0 <= score <= 100
    assert score == sum(breakdown.values())
    assert isinstance(reasons, list)


def test_position_size_respects_risk_and_allocation():
    data = add_indicators(synthetic_uptrend())
    settings = RiskSettings(capital=1_000_000, risk_percent=0.5, max_allocation_percent=10)
    plan = calculate_trade_plan(data, settings, regime_multiplier=1.0)
    assert plan["quantity"] >= 0
    assert plan["position_value"] <= 100_000 + plan["entry"]
    assert plan["rupee_risk"] <= 5_000 + 1e-6


def test_defensive_regime_produces_zero_quantity():
    data = add_indicators(synthetic_uptrend())
    settings = RiskSettings(capital=1_000_000, risk_percent=0.5, max_allocation_percent=10)
    plan = calculate_trade_plan(data, settings, regime_multiplier=0.0)
    assert plan["quantity"] == 0
