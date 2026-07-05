from __future__ import annotations

"""fx-bands 核心邏輯（無 Streamlit 依賴）。

供三個入口共用：
- fx_bands_app.py            Streamlit UI
- scripts/monthly_signal.py  GitHub Actions 每月訊號通知
- tests/                     pytest 單元測試
"""

import numpy as np
import pandas as pd
import yfinance as yf

__version__ = "1.2.0"

# ── 幣別預設 ──────────────────────────────────────────────

CURRENCY_PRESETS: dict[str, dict] = {
    "USD/TWD (美元/台幣)": {
        "ticker": "TWD=X",
        "label": "TWD / 1 USD",
        "fixed_buy_default": 31.0,
        "fixed_sell_default": 33.5,
    },
    "EUR/USD (歐元/美元)": {
        "ticker": "EURUSD=X",
        "label": "USD / 1 EUR",
        "fixed_buy_default": 1.05,
        "fixed_sell_default": 1.15,
    },
    "GBP/USD (英鎊/美元)": {
        "ticker": "GBPUSD=X",
        "label": "USD / 1 GBP",
        "fixed_buy_default": 1.22,
        "fixed_sell_default": 1.32,
    },
    "USD/JPY (美元/日圓)": {
        "ticker": "JPY=X",
        "label": "JPY / 1 USD",
        "fixed_buy_default": 140.0,
        "fixed_sell_default": 155.0,
    },
    "AUD/USD (澳幣/美元)": {
        "ticker": "AUDUSD=X",
        "label": "USD / 1 AUD",
        "fixed_buy_default": 0.62,
        "fixed_sell_default": 0.70,
    },
    "USD/CNY (美元/人民幣)": {
        "ticker": "CNY=X",
        "label": "CNY / 1 USD",
        "fixed_buy_default": 7.0,
        "fixed_sell_default": 7.4,
    },
    "自訂": {
        "ticker": "",
        "label": "",
        "fixed_buy_default": 1.0,
        "fixed_sell_default": 2.0,
    },
}

# ── 策略預設 ──────────────────────────────────────────────

PRESETS = {
    "自訂": {},
    "保守型": {
        "mode": "分位數(滾動)",
        "lookback_years": 10,
        "low_pct": 0.15,
        "high_pct": 0.85,
        "hysteresis_pct": 1.5,
        "scale_step_pct": 2.0,
        "cooldown_months": 3,
        "base_buy_amount": 1000,
        "max_monthly_amount": 2000,
    },
    "積極型": {
        "mode": "Bollinger(月線)",
        "boll_win": 48,
        "boll_k": 1.0,
        "hysteresis_pct": 0.5,
        "scale_step_pct": 1.0,
        "cooldown_months": 1,
        "base_buy_amount": 2000,
        "max_monthly_amount": 8000,
    },
    "平衡型": {
        "mode": "分位數(滾動)",
        "lookback_years": 10,
        "low_pct": 0.20,
        "high_pct": 0.80,
        "hysteresis_pct": 1.0,
        "scale_step_pct": 1.5,
        "cooldown_months": 2,
        "base_buy_amount": 1500,
        "max_monthly_amount": 4000,
    },
}

# ── 資料載入 ─────────────────────────────────────────────


def filter_bad_ticks(df: pd.DataFrame, window: int = 5, max_dev: float = 0.05) -> pd.DataFrame:
    """過濾疑似壞點：收盤價偏離滾動中位數超過 max_dev 的整列剔除。

    外匯日線單日波動極少超過 5%，但 yfinance 的匯率資料偶有跳點
    （小數點錯位、瞬間報價），會污染月收盤與分位數門檻。
    """
    if df.empty:
        return df
    med = df["Close"].rolling(window, center=True, min_periods=1).median()
    keep = (df["Close"] / med - 1).abs() < max_dev
    return df[keep]


def load_price(ticker: str, start: str, filter_outliers: bool = True) -> pd.DataFrame:
    """下載日線價格並標準化欄位。網路錯誤由呼叫端處理。"""
    df = yf.download(ticker, start=start, auto_adjust=True, progress=False)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close"]].dropna()
    if filter_outliers:
        df = filter_bad_ticks(df)
    return df


def to_monthly(df: pd.DataFrame, method: str = "last") -> pd.DataFrame:
    """將日線轉為月頻"""
    if method == "mean":
        m = df.resample("ME").mean(numeric_only=True)
    else:
        m = df.resample("ME").last()
    if isinstance(m.columns, pd.MultiIndex):
        m.columns = m.columns.get_level_values(0)
    return m.dropna()


# ── 門檻計算 ─────────────────────────────────────────────


def rolling_percentile(series: pd.Series, lookback: int, q: float) -> pd.Series:
    """計算滾動分位數"""
    return series.rolling(lookback, min_periods=max(12, int(lookback * 0.3))).quantile(q)


def compute_thresholds(
    price: pd.Series,
    mode: str,
    lookback_months: int = 120,
    low_pct: float = 0.2,
    high_pct: float = 0.8,
    boll_win: int = 60,
    boll_k: float = 1.5,
    fixed_buy: float | None = None,
    fixed_sell: float | None = None,
) -> pd.DataFrame:
    """計算買賣門檻"""
    out = pd.DataFrame(index=price.index)
    if mode == "分位數(滾動)":
        out["buy_thr"] = rolling_percentile(price, lookback_months, low_pct)
        out["sell_thr"] = rolling_percentile(price, lookback_months, high_pct)
    elif mode == "Bollinger(月線)":
        ma = price.rolling(boll_win, min_periods=max(12, boll_win // 3)).mean()
        sd = price.rolling(boll_win, min_periods=max(12, boll_win // 3)).std()
        out["buy_thr"] = ma - boll_k * sd
        out["sell_thr"] = ma + boll_k * sd
    elif mode == "固定門檻":
        if fixed_buy is None or fixed_sell is None:
            raise ValueError("固定門檻模式需要提供買入與賣出門檻")
        out["buy_thr"] = float(fixed_buy)
        out["sell_thr"] = float(fixed_sell)
    else:
        raise ValueError("未知的門檻模式")
    return out


def calc_trade_amounts_vectorized(
    df: pd.DataFrame,
    base_amount: float,
    scale_step_pct: float,
    max_amount: float,
) -> tuple:
    """向量化計算買賣金額（偏離門檻以百分比衡量，跨幣別意義一致）"""
    step_safe = max(scale_step_pct, 0.01)
    buy_thr = df["buy_thr_hys"].where(df["buy_thr_hys"] > 0)
    sell_thr = df["sell_thr_hys"].where(df["sell_thr_hys"] > 0)

    buy_mask = df["signal"] == "BUY"
    buy_gap_pct = np.maximum(0, (buy_thr - df["Close"]) / buy_thr * 100).fillna(0)
    buy_factor = 1 + (buy_gap_pct / step_safe).astype(int)
    buy_amt = np.where(
        buy_mask,
        np.minimum(base_amount * np.maximum(1, buy_factor), max_amount),
        0,
    )

    sell_mask = df["signal"] == "SELL"
    sell_gap_pct = np.maximum(0, (df["Close"] - sell_thr) / sell_thr * 100).fillna(0)
    sell_factor = 1 + (sell_gap_pct / step_safe).astype(int)
    sell_amt = np.where(
        sell_mask,
        np.minimum(base_amount * np.maximum(1, sell_factor), max_amount),
        0,
    )
    return buy_amt, sell_amt


# ── 回測引擎 ─────────────────────────────────────────────


def backtest_monthly(
    df: pd.DataFrame,
    hysteresis_pct: float = 1.0,
    cooldown_months: int = 2,
    trade_cost_bps: float = 10,
    base_buy_amount: float = 1000.0,
    scale_step_pct: float = 1.5,
    max_monthly_amount: float = 5000.0,
    local_rate_pct: float = 0.0,
    fx_rate_pct: float = 0.0,
) -> pd.DataFrame:
    """月頻回測。遲滯與分級步距以百分比計，跨幣別意義一致。

    會計模型：帳戶現金（cash_twd）只存放賣出所得且可再投入，
    買入資金優先動用帳戶現金，不足的部分計為外部投入（contribution_twd）。
    權益 equity_twd = 帳戶現金 + 持倉市值，恆為非負。

    利差（carry）：local_rate_pct 為本幣現金年利率、fx_rate_pct 為外幣存款
    年利率，各以幾何月利率每月複利；外幣利息以增加持有單位數模擬。
    """
    if hysteresis_pct < 0:
        raise ValueError("遲滯不可為負")
    if cooldown_months < 0:
        raise ValueError("冷卻期不可為負")
    if not 0 <= trade_cost_bps <= 1000:
        raise ValueError("交易成本需在合理範圍")
    if not -10 <= local_rate_pct <= 50 or not -10 <= fx_rate_pct <= 50:
        raise ValueError("利率需在 -10% ~ 50% 範圍")

    trade_cost = trade_cost_bps / 10000.0
    local_m = (1 + local_rate_pct / 100) ** (1 / 12) - 1
    fx_m = (1 + fx_rate_pct / 100) ** (1 / 12) - 1
    df = df.copy()

    df["buy_thr_hys"] = (df["buy_thr"] * (1 - hysteresis_pct / 100)).ffill()
    df["sell_thr_hys"] = (df["sell_thr"] * (1 + hysteresis_pct / 100)).ffill()

    # 向量化信號產生
    close = df["Close"].values
    buy_h = df["buy_thr_hys"].values
    sell_h = df["sell_thr_hys"].values

    conditions = [
        np.isnan(close) | np.isnan(buy_h) | np.isnan(sell_h),
        close <= buy_h,
        close >= sell_h,
    ]
    choices = ["HOLD", "BUY", "SELL"]
    raw_signals = np.select(conditions, choices, default="HOLD")

    # 套用冷卻期（需循序處理）
    sig = []
    last_trade_i = -(10**9)
    for i, s in enumerate(raw_signals):
        if s != "HOLD" and (i - last_trade_i) < cooldown_months:
            sig.append("HOLD")
        else:
            sig.append(s)
            if s != "HOLD":
                last_trade_i = i
    df["signal"] = sig

    # 向量化計算金額
    df["buy_amt"], df["sell_amt"] = calc_trade_amounts_vectorized(
        df, base_buy_amount, scale_step_pct, max_monthly_amount
    )
    df["buy_amt"] = df["buy_amt"].fillna(0)
    df["sell_amt"] = df["sell_amt"].fillna(0)

    # 逐月模擬
    usd_units = 0.0
    cash_twd = 0.0
    units_hist = []
    cash_hist = []
    equity_hist = []
    contrib_hist = []
    buy_cost_hist = []
    sell_proceeds_hist = []

    for _, row in df.iterrows():
        # 上月底持有的部位先計一個月利息（月底交易前）
        cash_twd *= 1 + local_m
        usd_units *= 1 + fx_m

        px = float(row["Close"]) if not pd.isna(row["Close"]) else 0.0
        contribution = 0.0
        buy_cost = 0.0
        proceeds = 0.0

        if px <= 0:
            units_hist.append(usd_units)
            cash_hist.append(cash_twd)
            equity_hist.append(cash_twd)
            contrib_hist.append(0.0)
            buy_cost_hist.append(0.0)
            sell_proceeds_hist.append(0.0)
            continue

        action = row["signal"]
        buy_amt = float(row["buy_amt"]) if not pd.isna(row["buy_amt"]) else 0.0
        sell_amt = float(row["sell_amt"]) if not pd.isna(row["sell_amt"]) else 0.0

        if action == "BUY" and buy_amt > 0:
            buy_cost = buy_amt * (1 + trade_cost)
            usd_units += buy_amt / px
            if cash_twd >= buy_cost:
                cash_twd -= buy_cost
            else:
                contribution = buy_cost - cash_twd
                cash_twd = 0.0
        elif action == "SELL" and sell_amt > 0:
            max_sell_twd = usd_units * px
            sell_amt = min(sell_amt, max_sell_twd)
            usd_sold = sell_amt / px
            proceeds = sell_amt * (1 - trade_cost)
            usd_units -= usd_sold
            cash_twd += proceeds

        units_hist.append(usd_units)
        cash_hist.append(cash_twd)
        equity_hist.append(cash_twd + usd_units * px)
        contrib_hist.append(contribution)
        buy_cost_hist.append(buy_cost)
        sell_proceeds_hist.append(proceeds)

    df["usd_units"] = units_hist
    df["cash_twd"] = cash_hist
    df["equity_twd"] = equity_hist
    df["contribution_twd"] = contrib_hist
    df["invested_cum_twd"] = np.cumsum(contrib_hist)
    df["buy_cost_twd"] = buy_cost_hist
    df["sell_proceeds_twd"] = sell_proceeds_hist
    return df


# ── 績效指標 ─────────────────────────────────────────────


def calculate_performance_metrics(bt: pd.DataFrame) -> dict:
    """計算績效指標（含 Sharpe / Sortino）

    權益 = 帳戶現金（賣出所得）+ 持倉市值；報酬率以累計外部投入為基準。
    """
    metrics: dict = {}

    metrics["total_trades"] = int((bt["signal"] != "HOLD").sum())
    metrics["buy_trades"] = int((bt["signal"] == "BUY").sum())
    metrics["sell_trades"] = int((bt["signal"] == "SELL").sum())

    equity = bt["equity_twd"].dropna()
    invested_cum = bt["invested_cum_twd"]
    total_invested = float(invested_cum.iloc[-1]) if len(invested_cum) > 0 else 0.0

    metrics["total_invested"] = total_invested
    metrics["total_buy_cost"] = float(bt["buy_cost_twd"].sum())
    metrics["total_sell_proceeds"] = float(bt["sell_proceeds_twd"].sum())
    metrics["max_monthly_contribution"] = float(bt["contribution_twd"].max()) if len(bt) > 0 else 0.0

    if len(equity) > 0 and total_invested > 0:
        metrics["final_equity"] = float(equity.iloc[-1])

        # 總報酬率 / 年化報酬（自首次投入起算）
        metrics["total_return"] = metrics["final_equity"] / total_invested - 1
        contrib_idx = bt.index[bt["contribution_twd"] > 0]
        years = len(bt.loc[contrib_idx[0]:]) / 12 if len(contrib_idx) > 0 else 0
        if years > 0:
            metrics["annualized_return"] = (1 + metrics["total_return"]) ** (1 / years) - 1
        else:
            metrics["annualized_return"] = 0

        # 最大回撤：以「權益 ÷ 累計投入」淨值比計算，排除投入金流影響
        active = invested_cum > 0
        ratio = bt.loc[active, "equity_twd"] / invested_cum[active]
        ratio = ratio.dropna()
        if len(ratio) > 1:
            cummax = ratio.expanding().max()
            metrics["max_drawdown"] = float(((ratio - cummax) / cummax).min())
        else:
            metrics["max_drawdown"] = 0

        # Sharpe / Sortino（月頻 → 年化），月報酬先扣除當月外部投入
        eq = bt["equity_twd"]
        prev = eq.shift(1)
        monthly_returns = ((eq - bt["contribution_twd"]) / prev - 1)[prev > 0].dropna()
        if len(monthly_returns) > 1:
            rf_monthly = 0.0
            excess = monthly_returns - rf_monthly
            mean_excess = excess.mean()
            std_all = excess.std()
            downside = excess[excess < 0]
            std_down = downside.std() if len(downside) > 0 else np.nan

            metrics["sharpe"] = (mean_excess / std_all * np.sqrt(12)) if std_all > 0 else np.nan
            metrics["sortino"] = (mean_excess / std_down * np.sqrt(12)) if (pd.notna(std_down) and std_down > 0) else np.nan
        else:
            metrics["sharpe"] = np.nan
            metrics["sortino"] = np.nan
    else:
        metrics["final_equity"] = float(equity.iloc[-1]) if len(equity) > 0 else 0
        metrics["max_drawdown"] = 0
        metrics["total_return"] = 0
        metrics["annualized_return"] = 0
        metrics["sharpe"] = np.nan
        metrics["sortino"] = np.nan

    return metrics


# ── DCA 基準線 ────────────────────────────────────────────


def benchmark_dca(bt: pd.DataFrame, fx_rate_pct: float = 0.0) -> pd.Series:
    """
    計算 DCA（定期定額）基準線（向量化）。
    將策略的累計外部投入平均分配到每個月買入並持有，外幣部位
    按 fx_rate_pct 年利率每月複利（與策略回測同一計息方式）。
    注意：總投入取自策略全期結果（含前視），僅供事後對照。
    回傳與 bt 同 index 的權益序列。
    """
    total_invested = float(bt["invested_cum_twd"].iloc[-1]) if len(bt) > 0 else 0.0
    px = bt["Close"]
    valid = px > 0
    n_months = int(valid.sum())
    if n_months == 0 or total_invested <= 0:
        return pd.Series(0.0, index=bt.index)

    fx_m = (1 + fx_rate_pct / 100) ** (1 / 12) - 1
    monthly_invest = total_invested / n_months

    # units_t = Σ_{s≤t} (monthly/px_s) × (1+fx_m)^(t−s)，用折現技巧向量化
    t = np.arange(len(bt), dtype=float)
    growth = (1.0 + fx_m) ** t
    contrib = (monthly_invest / px.where(valid)).fillna(0.0).to_numpy() / growth
    units = pd.Series(np.cumsum(contrib) * growth, index=bt.index)
    return (units * px.where(valid).ffill().fillna(0.0)).astype(float)


# ── 風險評估 ─────────────────────────────────────────────


def get_risk_level(params: dict) -> tuple[str, str]:
    """根據參數評估風險等級"""
    risk_score = 0
    if params.get("max_monthly_amount", 0) > 3000:
        risk_score += 2
    if params.get("cooldown_months", 0) < 2:
        risk_score += 1
    if params.get("hysteresis_pct", 0) < 0.5:
        risk_score += 1
    if params.get("mode") == "固定門檻":
        risk_score += 1

    if risk_score >= 4:
        return "🔴 高風險", "交易頻繁且金額較大，需要充足資金"
    elif risk_score >= 2:
        return "🟡 中風險", "適度交易，建議保留足夠現金緩衝"
    else:
        return "🟢 低風險", "保守策略，適合長期持有"


# ── 參數敏感度 ────────────────────────────────────────────


def run_sensitivity(
    m: pd.DataFrame,
    lookback_months: int,
    hysteresis_pct: float,
    cooldown_months: int,
    trade_cost_bps: float,
    base_buy_amount: float,
    scale_step_pct: float,
    max_monthly_amount: float,
    low_range: list[float],
    high_range: list[float],
    local_rate_pct: float = 0.0,
    fx_rate_pct: float = 0.0,
) -> pd.DataFrame:
    """
    對分位數模式的 low_pct / high_pct 跑網格搜索，
    回傳 DataFrame (index=low_pct, columns=high_pct, values=總報酬率 %)。
    各組合投入金額不同，故以報酬率而非最終權益比較。
    每個分位數的滾動門檻只算一次（低/高共用快取）。
    """
    qs = sorted({*low_range, *high_range})
    qmap = {q: rolling_percentile(m["Close"], lookback_months, q) for q in qs}

    results = pd.DataFrame(index=low_range, columns=high_range, dtype=float)
    for lp in low_range:
        for hp in high_range:
            if lp >= hp:
                results.loc[lp, hp] = np.nan
                continue
            try:
                m2 = m.copy()
                m2["buy_thr"] = qmap[lp]
                m2["sell_thr"] = qmap[hp]
                bt_tmp = backtest_monthly(
                    m2,
                    hysteresis_pct=hysteresis_pct,
                    cooldown_months=cooldown_months,
                    trade_cost_bps=trade_cost_bps,
                    base_buy_amount=base_buy_amount,
                    scale_step_pct=scale_step_pct,
                    max_monthly_amount=max_monthly_amount,
                    local_rate_pct=local_rate_pct,
                    fx_rate_pct=fx_rate_pct,
                )
                eq = bt_tmp["equity_twd"].dropna()
                inv = bt_tmp["invested_cum_twd"].iloc[-1]
                if len(eq) > 0 and inv > 0:
                    results.loc[lp, hp] = (eq.iloc[-1] / inv - 1) * 100
                else:
                    results.loc[lp, hp] = np.nan
            except Exception:
                results.loc[lp, hp] = np.nan
    return results


# ── 樣本外驗證 ────────────────────────────────────────────


def walk_forward_validate(
    m: pd.DataFrame,
    lookback_months: int,
    low_range: list[float],
    high_range: list[float],
    current_low: float,
    current_high: float,
    train_frac: float = 0.7,
    **bt_kwargs,
) -> dict:
    """訓練/測試分段驗證（分位數模式）。

    在訓練段用網格搜索挑出總報酬率最高的參數，再看該參數在測試段的
    表現，並與目前使用的參數對照，評估過擬合風險。
    門檻以完整序列滾動計算（因果、無前視），之後才切段回測，
    讓測試段一開始就有可用門檻。
    """
    if not 0.5 <= train_frac <= 0.9:
        raise ValueError("train_frac 需在 0.5 ~ 0.9 之間")
    split = int(len(m) * train_frac)
    if split < 24 or len(m) - split < 12:
        raise ValueError("資料不足以切分（訓練段至少 24 個月、測試段至少 12 個月）")

    qs = sorted({*low_range, *high_range, current_low, current_high})
    qmap = {q: rolling_percentile(m["Close"], lookback_months, q) for q in qs}

    def seg_return(lp: float, hp: float, seg: slice) -> float:
        m2 = m.copy()
        m2["buy_thr"] = qmap[lp]
        m2["sell_thr"] = qmap[hp]
        bt = backtest_monthly(m2.iloc[seg], **bt_kwargs)
        inv = bt["invested_cum_twd"].iloc[-1]
        eq = bt["equity_twd"].dropna()
        if len(eq) == 0 or inv <= 0:
            return np.nan
        return float(eq.iloc[-1] / inv - 1)

    train_seg = slice(0, split)
    test_seg = slice(split, len(m))

    best_ret, best_lp, best_hp = np.nan, None, None
    for lp in low_range:
        for hp in high_range:
            if lp >= hp:
                continue
            r = seg_return(lp, hp, train_seg)
            if pd.notna(r) and (best_lp is None or r > best_ret):
                best_ret, best_lp, best_hp = r, lp, hp

    if best_lp is None:
        raise ValueError("訓練段無有效結果（可能觸發次數為零），請放寬網格範圍")

    return {
        "split_date": m.index[split],
        "best_low": best_lp,
        "best_high": best_hp,
        "best_train_return": best_ret,
        "best_test_return": seg_return(best_lp, best_hp, test_seg),
        "current_train_return": seg_return(current_low, current_high, train_seg),
        "current_test_return": seg_return(current_low, current_high, test_seg),
    }
