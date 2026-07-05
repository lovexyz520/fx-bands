from __future__ import annotations

"""每月 FX 買賣帶訊號檢查（GitHub Actions 用，無 Streamlit 依賴）。

用法：python scripts/monthly_signal.py
參數全部走環境變數（見 main() 內預設值），與 app 的分位數模式邏輯完全共用
fx_core。訊號摘要輸出到 stdout；在 GitHub Actions 內同時寫入 GITHUB_OUTPUT
（signal / summary），由 workflow 決定是否開 issue 通知。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fx_core as core  # noqa: E402


def _env(key: str, cast, default):
    raw = os.environ.get(key)
    if raw is None or raw == "":
        return default
    try:
        return cast(raw)
    except (ValueError, TypeError):
        return default


def main() -> int:
    ticker = _env("FX_TICKER", str, "TWD=X")
    start = _env("FX_START", str, "2010-01-01")
    lookback_years = _env("FX_LOOKBACK_YEARS", int, 10)
    low_pct = _env("FX_LOW_PCT", float, 0.20)
    high_pct = _env("FX_HIGH_PCT", float, 0.80)
    hysteresis_pct = _env("FX_HYSTERESIS_PCT", float, 1.0)
    cooldown_months = _env("FX_COOLDOWN_MONTHS", int, 2)
    trade_cost_bps = _env("FX_COST_BPS", float, 10.0)
    base_buy_amount = _env("FX_BASE_AMOUNT", float, 1000.0)
    scale_step_pct = _env("FX_SCALE_STEP_PCT", float, 1.5)
    max_monthly_amount = _env("FX_MAX_AMOUNT", float, 5000.0)
    local_rate_pct = _env("FX_LOCAL_RATE_PCT", float, 0.0)
    fx_rate_pct = _env("FX_RATE_PCT", float, 0.0)

    df = core.load_price(ticker, start)
    if df.empty:
        print(f"錯誤：下載不到 {ticker} 的資料")
        return 1

    m = core.to_monthly(df)
    thr = core.compute_thresholds(
        m["Close"], "分位數(滾動)",
        lookback_months=lookback_years * 12,
        low_pct=low_pct, high_pct=high_pct,
    )
    bt = core.backtest_monthly(
        m.join(thr, how="left"),
        hysteresis_pct=hysteresis_pct,
        cooldown_months=cooldown_months,
        trade_cost_bps=trade_cost_bps,
        base_buy_amount=base_buy_amount,
        scale_step_pct=scale_step_pct,
        max_monthly_amount=max_monthly_amount,
        local_rate_pct=local_rate_pct,
        fx_rate_pct=fx_rate_pct,
    )

    bt_valid = bt.dropna(subset=["equity_twd"])
    if bt_valid.empty:
        print("錯誤：無有效回測資料")
        return 1

    latest = bt_valid.iloc[-1]
    month = bt_valid.index[-1].strftime("%Y-%m")
    signal = str(latest["signal"])

    if signal == "BUY":
        action = f"分批買進，本月建議金額 ≈ {latest['buy_amt']:,.0f}"
    elif signal == "SELL":
        action = f"分批賣出，本月建議金額 ≈ {latest['sell_amt']:,.0f}"
    else:
        action = "持有 / 觀望，暫不交易"

    summary = "\n".join([
        f"## FX 買賣帶月訊號 — {ticker}（{month}）",
        "",
        f"- **訊號**: {signal} — {action}",
        f"- **月收盤**: {latest['Close']:.4f}",
        f"- **買入門檻（含遲滯）**: {latest['buy_thr_hys']:.4f}",
        f"- **賣出門檻（含遲滯）**: {latest['sell_thr_hys']:.4f}",
        f"- **參數**: 回看 {lookback_years} 年、分位數 {low_pct:.2f}/{high_pct:.2f}、"
        f"遲滯 {hysteresis_pct:g}%、冷卻 {cooldown_months} 月",
        "",
        "> 注意：月初執行時最後一根月線僅含上月完整資料；本訊號基於上一個完整月收盤。",
        "> 本工具僅供研究與教育用途，非投資建議。",
    ])
    print(summary)

    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"signal={signal}\n")
            f.write("summary<<FX_EOF\n" + summary + "\nFX_EOF\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
