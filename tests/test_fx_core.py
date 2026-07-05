# -*- coding: utf-8 -*-
"""fx_core 單元測試（純合成資料，不連網）"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fx_core as core  # noqa: E402

IDX = pd.date_range("2015-01-31", periods=120, freq="ME")


def _flat_df(price: float = 30.0, n: int = 120) -> pd.DataFrame:
    idx = pd.date_range("2015-01-31", periods=n, freq="ME")
    return pd.DataFrame({"Open": price, "High": price, "Low": price, "Close": price}, index=idx)


def _random_df(seed: int = 42, n: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2015-01-31", periods=n, freq="ME")
    price = pd.Series(30 + np.cumsum(rng.normal(0, 0.3, n)), index=idx).clip(lower=20)
    return pd.DataFrame({"Open": price, "High": price, "Low": price, "Close": price})


def _run_fixed(df: pd.DataFrame, **kwargs) -> pd.DataFrame:
    """固定門檻 31/40 → 平價 30 時每月觸發買入"""
    thr = core.compute_thresholds(df["Close"], "固定門檻", fixed_buy=31.0, fixed_sell=40.0)
    defaults = dict(
        hysteresis_pct=1.0, cooldown_months=1, trade_cost_bps=0,
        base_buy_amount=1000, scale_step_pct=1.5, max_monthly_amount=5000,
    )
    return core.backtest_monthly(df.join(thr), **{**defaults, **kwargs})


# ── 會計模型不變量 ────────────────────────────────────────


def test_flat_price_zero_return():
    """平價 + 零成本 + 零利率 → 總報酬率精確為 0"""
    bt = _run_fixed(_flat_df())
    p = core.calculate_performance_metrics(bt)
    assert p["buy_trades"] == 120
    assert p["total_invested"] > 0
    assert abs(p["total_return"]) < 1e-9
    assert abs(p["max_drawdown"]) < 1e-9


def test_cash_and_equity_never_negative():
    bt = _run_fixed(_random_df())
    assert (bt["cash_twd"] >= -1e-9).all()
    assert (bt["equity_twd"] >= -1e-9).all()


def test_hysteresis_is_percent_based():
    bt = _run_fixed(_flat_df())
    assert bt["buy_thr_hys"].iloc[0] == pytest.approx(31.0 * 0.99)
    assert bt["sell_thr_hys"].iloc[0] == pytest.approx(40.0 * 1.01)


def test_metrics_sane_on_random_walk():
    df = _random_df()
    thr = core.compute_thresholds(df["Close"], "分位數(滾動)", lookback_months=60, low_pct=0.2, high_pct=0.8)
    bt = core.backtest_monthly(
        df.join(thr), hysteresis_pct=1.0, cooldown_months=2, trade_cost_bps=10,
        base_buy_amount=1000, scale_step_pct=1.5, max_monthly_amount=5000,
    )
    p = core.calculate_performance_metrics(bt)
    assert -1 <= p["max_drawdown"] <= 0
    assert -1 < p["total_return"] < 5
    # 賣出所得再投入後，外部投入 ≤ 累計買入成本
    assert p["total_invested"] <= p["total_buy_cost"] + 1e-9


# ── 利差（Carry）─────────────────────────────────────────


def test_carry_fx_interest_increases_return():
    """平價但外幣年息 6% → 報酬全來自利息，必為正且單位數成長"""
    bt0 = _run_fixed(_flat_df())
    bt6 = _run_fixed(_flat_df(), fx_rate_pct=6.0)
    p0 = core.calculate_performance_metrics(bt0)
    p6 = core.calculate_performance_metrics(bt6)
    assert p6["total_return"] > p0["total_return"] + 0.01
    assert bt6["usd_units"].iloc[-1] > bt0["usd_units"].iloc[-1]


def test_carry_local_interest_on_cash():
    """有賣出所得時，本幣利率讓現金成長"""
    df = _flat_df()
    # 門檻設計成先買後賣：價格 30，買門檻 31（觸發），改造：前半 25 買、後半 40 賣
    px = pd.Series([25.0] * 60 + [45.0] * 60, index=df.index)
    df2 = pd.DataFrame({"Open": px, "High": px, "Low": px, "Close": px})
    thr = core.compute_thresholds(df2["Close"], "固定門檻", fixed_buy=30.0, fixed_sell=40.0)
    kwargs = dict(hysteresis_pct=0.0, cooldown_months=1, trade_cost_bps=0,
                  base_buy_amount=1000, scale_step_pct=100.0, max_monthly_amount=1000)
    bt0 = core.backtest_monthly(df2.join(thr), **kwargs)
    bt5 = core.backtest_monthly(df2.join(thr), local_rate_pct=5.0, **kwargs)
    assert bt5["equity_twd"].iloc[-1] > bt0["equity_twd"].iloc[-1]


def test_invalid_rate_raises():
    with pytest.raises(ValueError):
        _run_fixed(_flat_df(), fx_rate_pct=99.0)


# ── DCA 基準線 ────────────────────────────────────────────


def test_dca_flat_price_equals_invested():
    bt = _run_fixed(_flat_df())
    dca = core.benchmark_dca(bt)
    p = core.calculate_performance_metrics(bt)
    assert dca.iloc[-1] == pytest.approx(p["total_invested"])


def test_dca_with_fx_interest_grows():
    bt = _run_fixed(_flat_df())
    dca0 = core.benchmark_dca(bt, fx_rate_pct=0.0)
    dca6 = core.benchmark_dca(bt, fx_rate_pct=6.0)
    assert dca6.iloc[-1] > dca0.iloc[-1]


# ── 壞點過濾 ─────────────────────────────────────────────


def test_filter_bad_ticks_removes_spike():
    n = 60
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = pd.Series(31.0, index=idx)
    close.iloc[30] = 3.1  # 小數點錯位壞點
    df = pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close})
    out = core.filter_bad_ticks(df)
    assert len(out) == n - 1
    assert (out["Close"] > 30).all()


def test_filter_bad_ticks_keeps_normal_moves():
    rng = np.random.default_rng(7)
    idx = pd.date_range("2024-01-01", periods=250, freq="B")
    close = pd.Series(31 * np.cumprod(1 + rng.normal(0, 0.003, 250)), index=idx)
    df = pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close})
    out = core.filter_bad_ticks(df)
    assert len(out) == len(df)  # 正常日波動不應被誤刪


# ── 敏感度 / 樣本外驗證 ──────────────────────────────────


def test_sensitivity_returns_percent():
    df = _random_df()
    res = core.run_sensitivity(
        df, 60, 1.0, 2, 10, 1000, 1.5, 5000,
        [0.15, 0.25], [0.75, 0.85],
    )
    assert res.shape == (2, 2)
    vals = res.values.astype(float)
    finite = vals[np.isfinite(vals)]
    assert len(finite) > 0
    assert (np.abs(finite) < 500).all()  # 報酬率 %，不該是權益絕對值


def test_walk_forward_smoke():
    df = _random_df(seed=1, n=180)
    wf = core.walk_forward_validate(
        df, 60, [0.15, 0.25, 0.35], [0.65, 0.75, 0.85],
        current_low=0.20, current_high=0.80, train_frac=0.7,
        hysteresis_pct=1.0, cooldown_months=2, trade_cost_bps=10,
        base_buy_amount=1000, scale_step_pct=1.5, max_monthly_amount=5000,
    )
    assert wf["best_low"] < wf["best_high"]
    assert wf["split_date"] == df.index[int(len(df) * 0.7)]
    assert pd.notna(wf["best_train_return"])


def test_walk_forward_insufficient_data_raises():
    with pytest.raises(ValueError):
        core.walk_forward_validate(
            _random_df(n=30), 60, [0.2], [0.8],
            current_low=0.2, current_high=0.8, train_frac=0.7,
        )


# ── 風險等級 ─────────────────────────────────────────────


def test_risk_levels():
    high, _ = core.get_risk_level(
        {"mode": "固定門檻", "max_monthly_amount": 8000, "cooldown_months": 1, "hysteresis_pct": 0.3}
    )
    low, _ = core.get_risk_level(
        {"mode": "分位數(滾動)", "max_monthly_amount": 2000, "cooldown_months": 3, "hysteresis_pct": 1.5}
    )
    assert "高風險" in high
    assert "低風險" in low
