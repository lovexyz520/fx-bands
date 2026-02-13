from __future__ import annotations

# fx-bands v1.0.0 — 外匯月頻「買賣帶」回測與決策工具
# 執行：uv run streamlit run fx_bands_app.py

import numpy as np
import pandas as pd
import yfinance as yf
import streamlit as st
import plotly.graph_objects as go
from datetime import date, datetime

_NOW = datetime.now()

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
        "hysteresis": 0.5,
        "cooldown_months": 3,
        "base_buy_amount": 1000,
        "max_monthly_amount": 2000,
    },
    "積極型": {
        "mode": "Bollinger(月線)",
        "boll_win": 48,
        "boll_k": 1.0,
        "hysteresis": 0.2,
        "cooldown_months": 1,
        "base_buy_amount": 2000,
        "max_monthly_amount": 8000,
    },
    "平衡型": {
        "mode": "分位數(滾動)",
        "lookback_years": 10,
        "low_pct": 0.20,
        "high_pct": 0.80,
        "hysteresis": 0.3,
        "cooldown_months": 2,
        "base_buy_amount": 1500,
        "max_monthly_amount": 4000,
    },
}

# ── Helpers ───────────────────────────────────────────────

st.set_page_config(page_title="FX 月頻買賣帶決策", page_icon="💵", layout="wide")

# ── 頁面切換 ─────────────────────────────────────────────

_page = st.sidebar.radio("頁面", ["💵 決策工具", "📖 使用說明"], horizontal=True)

if _page == "📖 使用說明":
    st.title("📖 使用說明")
    st.caption("各項參數與指標的詳細說明")

    st.header("一、買賣帶模式")

    st.subheader("1. 分位數(滾動)")
    st.markdown("""
用過去 N 年的月資料，計算滾動分位數作為動態門檻。

| 參數 | 說明 |
|------|------|
| **回看年數** | 用過去幾年的資料計算分位數。年數越長門檻越穩定，越短越貼近近期走勢 |
| **買入分位數** | 價格低於此分位數 → 觸發買入。例如 0.20 表示低於歷史 20% 水位就買 |
| **賣出分位數** | 價格高於此分位數 → 觸發賣出。例如 0.80 表示高於歷史 80% 水位就賣 |
""")

    st.subheader("2. Bollinger(月線)")
    st.markdown("""
用月頻收盤價的移動平均 (MA) 與標準差 (SD) 建構通道：
- **買入門檻** = MA − k × SD
- **賣出門檻** = MA + k × SD

| 參數 | 說明 |
|------|------|
| **窗口(月)** | 計算 MA 與 SD 的月數。窗口越大帶越平滑穩定，越小越敏感跟隨近期波動 |
| **寬度 k** | 帶離均線幾倍標準差。k 越小帶越窄、觸發越頻繁；k 越大帶越寬、只有極端行情才觸發 |
""")

    st.subheader("3. 固定門檻")
    st.markdown("""
手動指定固定的買入與賣出價位，不隨歷史資料變動。適合對目標價位有明確判斷的使用者。
""")

    st.markdown("---")
    st.header("二、交易規則")

    st.markdown("""
| 參數 | 說明 |
|------|------|
| **遲滯 (Hysteresis)** | 將買入門檻往下推、賣出門檻往上推一個緩衝值。避免價格在門檻附近反覆震盪時頻繁切換訊號。值越大越不容易觸發 |
| **冷卻期(月)** | 每次交易後強制等待 N 個月才允許下一次交易。防止短期內密集進出 |
| **交易成本 (bps)** | 模擬每次買賣的手續費與價差，以基點 (basis points) 表示。10 bps = 0.1%，買入時多付、賣出時少收 |
""")

    st.markdown("---")
    st.header("三、金額與分級")

    st.markdown("""
觸發買入或賣出時，交易金額依「偏離門檻的程度」分級放大：

| 參數 | 說明 |
|------|------|
| **基準每月金額** | 觸發訊號時的最低交易金額 |
| **分級步距** | 價格每超過門檻多少元，金額就多乘一倍。步距越小加碼越快，越大加碼越慢 |
| **單月金額上限** | 不管偏離多遠，單月最多交易這個金額，封頂保護 |
""")

    st.markdown("""
**範例**（基準 1,000、步距 0.5、上限 5,000）：

| 偏離門檻 | 倍數 | 實際金額 |
|----------|------|----------|
| 0.3 元 | 1× | 1,000 |
| 0.5 元 | 2× | 2,000 |
| 1.0 元 | 3× | 3,000 |
| 2.5 元 | 6× | 5,000（觸及上限） |
""")

    st.markdown("---")
    st.header("四、績效指標")

    st.markdown("""
| 指標 | 說明 |
|------|------|
| **總報酬率** | (最終權益 ÷ 累計投入 − 1) × 100% |
| **年化報酬** | 總報酬率換算成每年的複合成長率 |
| **最大回撤** | 從歷史高點到最低點的最大跌幅，衡量最壞情況的虧損幅度 |
| **Sharpe Ratio** | (月均超額報酬 ÷ 月報酬標準差) × √12。衡量每承擔一單位風險可獲得的報酬，越高越好 |
| **Sortino Ratio** | 與 Sharpe 類似，但只計算下行波動（虧損），對正向波動不扣分。越高越好 |
| **DCA 對比** | 將策略的總投入金額平均分配到每月（定期定額），比較兩者的最終權益差異 |
""")

    st.markdown("---")
    st.header("五、風險等級")

    st.markdown("""
系統根據參數組合自動評估風險：

| 條件 | 風險加分 |
|------|----------|
| 單月金額上限 > 3,000 | +2 |
| 冷卻期 < 2 個月 | +1 |
| 遲滯 < 0.2 | +1 |
| 使用固定門檻模式 | +1 |

- 🟢 **低風險**（0-1 分）：保守策略，適合長期持有
- 🟡 **中風險**（2-3 分）：適度交易，建議保留足夠現金緩衝
- 🔴 **高風險**（4+ 分）：交易頻繁且金額較大，需要充足資金
""")

    st.markdown("---")
    st.header("六、快速配置方案")

    st.markdown("""
| 方案 | 模式 | 特色 |
|------|------|------|
| **保守型** | 分位數(滾動) | 低分位 15% / 高分位 85%，冷卻 3 個月，月上限 2,000 |
| **平衡型** | 分位數(滾動) | 低分位 20% / 高分位 80%，冷卻 2 個月，月上限 4,000 |
| **積極型** | Bollinger(月線) | k=1.0（窄帶），冷卻 1 個月，月上限 8,000 |

選擇後仍可在各參數欄位自行微調。
""")

    st.markdown("---")
    st.caption("⚠️ 本工具僅供研究與教育用途，非投資建議。歷史績效不代表未來表現。")
    st.stop()

# ── Helpers ──────────────────────────────────────────────


@st.cache_data(ttl=3600, show_spinner=False)
def load_price(ticker: str, start: str) -> pd.DataFrame:
    """下載價格資料，帶 1 小時快取"""
    try:
        df = yf.download(ticker, start=start, auto_adjust=True, progress=False)
        if df.empty:
            return pd.DataFrame()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df[["Open", "High", "Low", "Close"]].dropna()
    except Exception as e:
        st.error(f"資料下載失敗: {e}")
        return pd.DataFrame()


def to_monthly(df: pd.DataFrame, method: str = "last") -> pd.DataFrame:
    """將日線轉為月頻"""
    if method == "mean":
        m = df.resample("ME").mean(numeric_only=True)
    else:
        m = df.resample("ME").last()
    if isinstance(m.columns, pd.MultiIndex):
        m.columns = m.columns.get_level_values(0)
    return m.dropna()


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
    scale_step: float,
    max_amount: float,
) -> tuple:
    """向量化計算買賣金額"""
    buy_mask = df["signal"] == "BUY"
    buy_gap = np.maximum(0, df["buy_thr_hys"] - df["Close"]).fillna(0)
    scale_step_safe = max(scale_step, 0.01)
    buy_factor = 1 + (buy_gap / scale_step_safe).fillna(0).astype(int)
    buy_amt = np.where(
        buy_mask,
        np.minimum(base_amount * np.maximum(1, buy_factor), max_amount),
        0,
    )

    sell_mask = df["signal"] == "SELL"
    sell_gap = np.maximum(0, df["Close"] - df["sell_thr_hys"]).fillna(0)
    sell_factor = 1 + (sell_gap / scale_step_safe).fillna(0).astype(int)
    sell_amt = np.where(
        sell_mask,
        np.minimum(base_amount * np.maximum(1, sell_factor), max_amount),
        0,
    )
    return buy_amt, sell_amt


# ── 回測引擎 ─────────────────────────────────────────────


def backtest_monthly(
    df: pd.DataFrame,
    hysteresis: float = 0.3,
    cooldown_months: int = 2,
    trade_cost_bps: int = 10,
    base_buy_amount: float = 1000.0,
    scale_step: float = 0.5,
    max_monthly_amount: float = 5000.0,
) -> pd.DataFrame:
    """月頻回測"""
    if hysteresis < 0:
        raise ValueError("遲滯不可為負")
    if cooldown_months < 0:
        raise ValueError("冷卻期不可為負")
    if not 0 <= trade_cost_bps <= 1000:
        raise ValueError("交易成本需在合理範圍")

    trade_cost = trade_cost_bps / 10000.0
    df = df.copy()

    df["buy_thr_hys"] = (df["buy_thr"] - hysteresis).ffill()
    df["sell_thr_hys"] = (df["sell_thr"] + hysteresis).ffill()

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
        df, base_buy_amount, scale_step, max_monthly_amount
    )
    df["buy_amt"] = df["buy_amt"].fillna(0)
    df["sell_amt"] = df["sell_amt"].fillna(0)

    # 逐月模擬
    usd_units = 0.0
    cash_twd = 0.0
    units_hist = []
    cash_hist = []
    equity_hist = []
    realized_flow = []

    for _, row in df.iterrows():
        px = float(row["Close"]) if not pd.isna(row["Close"]) else 0.0
        if px <= 0:
            units_hist.append(usd_units)
            cash_hist.append(cash_twd)
            equity_hist.append(cash_twd)
            realized_flow.append(0.0)
            continue

        action = row["signal"]
        buy_amt = float(row["buy_amt"]) if not pd.isna(row["buy_amt"]) else 0.0
        sell_amt = float(row["sell_amt"]) if not pd.isna(row["sell_amt"]) else 0.0

        flow = 0.0
        if action == "BUY" and buy_amt > 0:
            twd_spent = buy_amt * (1 + trade_cost)
            usd_bought = buy_amt / px
            usd_units += usd_bought
            cash_twd -= twd_spent
            flow -= twd_spent
        elif action == "SELL" and sell_amt > 0:
            max_sell_twd = usd_units * px
            sell_amt = min(sell_amt, max_sell_twd)
            usd_sold = sell_amt / px
            twd_received = sell_amt * (1 - trade_cost)
            usd_units -= usd_sold
            cash_twd += twd_received
            flow += twd_received

        units_hist.append(usd_units)
        cash_hist.append(cash_twd)
        equity_hist.append(cash_twd + usd_units * px)
        realized_flow.append(flow)

    df["usd_units"] = units_hist
    df["cash_twd"] = cash_hist
    df["equity_twd"] = equity_hist
    df["net_flow_twd"] = realized_flow
    return df


# ── 績效指標 ─────────────────────────────────────────────


def calculate_performance_metrics(bt: pd.DataFrame) -> dict:
    """計算績效指標（含 Sharpe / Sortino）"""
    metrics: dict = {}

    metrics["total_trades"] = int((bt["signal"] != "HOLD").sum())
    metrics["buy_trades"] = int((bt["signal"] == "BUY").sum())
    metrics["sell_trades"] = int((bt["signal"] == "SELL").sum())

    equity = bt["equity_twd"].dropna()
    if len(equity) > 0:
        metrics["final_equity"] = equity.iloc[-1]
        metrics["total_invested"] = bt["net_flow_twd"][bt["net_flow_twd"] < 0].sum()
        metrics["total_returned"] = bt["net_flow_twd"][bt["net_flow_twd"] > 0].sum()

        # 最大回撤
        cummax = equity.expanding().max()
        drawdown = (equity - cummax) / cummax
        metrics["max_drawdown"] = drawdown.min()

        # 年化報酬
        years = len(equity) / 12
        if years > 0 and metrics["total_invested"] < 0:
            metrics["total_return"] = metrics["final_equity"] / abs(metrics["total_invested"]) - 1
            metrics["annualized_return"] = (1 + metrics["total_return"]) ** (1 / years) - 1
        else:
            metrics["total_return"] = 0
            metrics["annualized_return"] = 0

        # Sharpe / Sortino（月頻 → 年化）
        monthly_returns = equity.pct_change().dropna()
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
        metrics["final_equity"] = 0
        metrics["total_invested"] = 0
        metrics["total_returned"] = 0
        metrics["max_drawdown"] = 0
        metrics["total_return"] = 0
        metrics["annualized_return"] = 0
        metrics["sharpe"] = np.nan
        metrics["sortino"] = np.nan

    metrics["min_cash"] = bt["cash_twd"].min()
    metrics["max_cash"] = bt["cash_twd"].max()
    return metrics


# ── DCA 基準線 ────────────────────────────────────────────


def benchmark_dca(bt: pd.DataFrame) -> pd.Series:
    """
    計算 DCA（定期定額）基準線。
    將策略的總投入金額平均分配到每個月。
    回傳與 bt 同 index 的權益序列。
    """
    total_invested = abs(bt["net_flow_twd"][bt["net_flow_twd"] < 0].sum())
    n_months = len(bt)
    if n_months == 0 or total_invested == 0:
        return pd.Series(0, index=bt.index)

    monthly_invest = total_invested / n_months
    units = 0.0
    cash = 0.0
    equity_list = []

    for _, row in bt.iterrows():
        px = float(row["Close"]) if not pd.isna(row["Close"]) else 0.0
        if px > 0:
            bought = monthly_invest / px
            units += bought
            cash -= monthly_invest
        equity_list.append(cash + units * px if px > 0 else cash)

    return pd.Series(equity_list, index=bt.index)


# ── 風險評估 ─────────────────────────────────────────────


def get_risk_level(params: dict) -> tuple[str, str]:
    """根據參數評估風險等級"""
    risk_score = 0
    if params.get("max_monthly_amount", 0) > 3000:
        risk_score += 2
    if params.get("cooldown_months", 0) < 2:
        risk_score += 1
    if params.get("hysteresis", 0) < 0.2:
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
    hysteresis: float,
    cooldown_months: int,
    trade_cost_bps: int,
    base_buy_amount: float,
    scale_step: float,
    max_monthly_amount: float,
    low_range: list[float],
    high_range: list[float],
) -> pd.DataFrame:
    """
    對分位數模式的 low_pct / high_pct 跑網格搜索，
    回傳 DataFrame (index=low_pct, columns=high_pct, values=最終權益)。
    """
    results = pd.DataFrame(index=low_range, columns=high_range, dtype=float)
    for lp in low_range:
        for hp in high_range:
            if lp >= hp:
                results.loc[lp, hp] = np.nan
                continue
            try:
                thr = compute_thresholds(
                    m["Close"], "分位數(滾動)",
                    lookback_months=lookback_months,
                    low_pct=lp, high_pct=hp,
                )
                m2 = m.join(thr, how="left", rsuffix="_thr")
                if "buy_thr" not in m2.columns:
                    continue
                bt_tmp = backtest_monthly(
                    m2,
                    hysteresis=hysteresis,
                    cooldown_months=cooldown_months,
                    trade_cost_bps=trade_cost_bps,
                    base_buy_amount=base_buy_amount,
                    scale_step=scale_step,
                    max_monthly_amount=max_monthly_amount,
                )
                eq = bt_tmp["equity_twd"].dropna()
                results.loc[lp, hp] = eq.iloc[-1] if len(eq) > 0 else np.nan
            except Exception:
                results.loc[lp, hp] = np.nan
    return results


# ═══════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════

st.sidebar.header("參數設定")

# ── 幣別選擇 ──
st.sidebar.markdown("**💱 幣別選擇**")
currency_choice = st.sidebar.selectbox("幣別", list(CURRENCY_PRESETS.keys()), index=0)
cur = CURRENCY_PRESETS[currency_choice]

if currency_choice == "自訂":
    ticker = st.sidebar.text_input("匯率代碼 (yfinance)", value="TWD=X", help="例：TWD=X, EURUSD=X")
    currency_label = st.sidebar.text_input("Y 軸標籤", value="TWD / 1 USD")
else:
    ticker = cur["ticker"]
    currency_label = cur["label"]

fixed_buy_default = cur["fixed_buy_default"]
fixed_sell_default = cur["fixed_sell_default"]

# ── 快速配置 ──
st.sidebar.markdown("---")
with st.sidebar.expander("📋 快速配置", expanded=True):
    preset_choice = st.selectbox("選擇預設方案", list(PRESETS.keys()), index=0)
    if preset_choice != "自訂":
        st.info(f"已套用 {preset_choice} 配置，可在下方微調")

preset = PRESETS.get(preset_choice, {})

# ── 資料設定 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**📊 資料與頻率**")
start_date = st.sidebar.date_input("起始日期", value=date(2010, 1, 1), format="YYYY-MM-DD")
agg_method = st.sidebar.selectbox("月資料種類", options=["月收盤(last)", "月平均(mean)"], index=0)
use_mean = agg_method.endswith("mean)")

# ── 策略模式 ──
st.sidebar.markdown("---")
mode = st.sidebar.selectbox(
    "買賣帶模式",
    ["分位數(滾動)", "Bollinger(月線)", "固定門檻"],
    index=["分位數(滾動)", "Bollinger(月線)", "固定門檻"].index(preset.get("mode", "分位數(滾動)")),
)

if mode == "分位數(滾動)":
    lookback_years = st.sidebar.slider(
        "分位數回看年數", 5, 15, preset.get("lookback_years", 10)
    )
    low_pct = st.sidebar.slider(
        "買入分位數(低於→買)", 0.05, 0.45, preset.get("low_pct", 0.20), step=0.05
    )
    high_pct = st.sidebar.slider(
        "賣出分位數(高於→賣)", 0.55, 0.95, preset.get("high_pct", 0.80), step=0.05
    )
    if low_pct >= high_pct:
        st.sidebar.error("❌ 買入分位數必須小於賣出分位數！")
        st.stop()
elif mode == "Bollinger(月線)":
    boll_win = st.sidebar.slider(
        "Bollinger 窗口(月)", 24, 120, preset.get("boll_win", 60), step=6
    )
    boll_k = st.sidebar.slider(
        "寬度 k", 0.5, 3.0, preset.get("boll_k", 1.5), step=0.1
    )
else:  # 固定門檻
    fixed_buy = st.sidebar.number_input(
        "固定買入門檻 (≤此價買)",
        value=fixed_buy_default,
        step=0.1,
        format="%.2f",
    )
    fixed_sell = st.sidebar.number_input(
        "固定賣出門檻 (≥此價賣)",
        value=fixed_sell_default,
        step=0.1,
        format="%.2f",
    )
    if fixed_buy >= fixed_sell:
        st.sidebar.error("❌ 買入門檻必須小於賣出門檻！")
        st.stop()

# ── 交易規則 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**⚙️ 交易規則**")
hysteresis = st.sidebar.number_input(
    "遲滯 (避免來回踩線)",
    value=preset.get("hysteresis", 0.3),
    step=0.1,
    format="%.1f",
    min_value=0.0,
)
cooldown_months = st.sidebar.slider(
    "交易冷卻期(月)", 1, 6, preset.get("cooldown_months", 2)
)
trade_cost_bps = st.sidebar.slider("單次交易成本 (bps)", 0, 50, 10)

# ── 金額設定 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**💰 金額與分級**")
base_buy_amount = st.sidebar.number_input(
    "基準每月金額",
    value=preset.get("base_buy_amount", 1000),
    step=100,
    min_value=100,
)
scale_step = st.sidebar.number_input(
    "分級步距 (每超過門檻多少元加1倍)",
    value=0.5,
    step=0.1,
    format="%.1f",
    min_value=0.1,
)
max_monthly_amount = st.sidebar.number_input(
    "單月金額上限",
    value=preset.get("max_monthly_amount", 5000),
    step=500,
    min_value=int(base_buy_amount),
)

# ── 風險評估 ──
params_dict = {
    "mode": mode,
    "max_monthly_amount": max_monthly_amount,
    "cooldown_months": cooldown_months,
    "hysteresis": hysteresis,
}
risk_level, risk_desc = get_risk_level(params_dict)
st.sidebar.markdown("---")
st.sidebar.markdown(f"**風險等級**: {risk_level}")
st.sidebar.caption(risk_desc)

# ═══════════════════════════════════════════════════════════
# LOAD & PREP DATA
# ═══════════════════════════════════════════════════════════

with st.spinner("📥 下載資料中..."):
    df_daily = load_price(ticker, str(start_date))

if df_daily.empty:
    st.error("❌ 下載不到資料，請檢查代碼或日期。")
    st.stop()

missing_pct = df_daily.isnull().sum().sum() / (len(df_daily) * len(df_daily.columns))
if missing_pct > 0.3:
    st.warning(f"⚠️ 資料缺失 {missing_pct:.1%}，結果可能不可靠")

m = to_monthly(df_daily, method="mean" if use_mean else "last")

# 計算門檻
try:
    if mode == "分位數(滾動)":
        thr = compute_thresholds(
            m["Close"], mode,
            lookback_months=lookback_years * 12,
            low_pct=low_pct, high_pct=high_pct,
        )
    elif mode == "Bollinger(月線)":
        thr = compute_thresholds(
            m["Close"], mode,
            boll_win=boll_win, boll_k=boll_k,
        )
    else:
        thr = compute_thresholds(
            m["Close"], mode,
            fixed_buy=fixed_buy, fixed_sell=fixed_sell,
        )
except Exception as e:
    st.error(f"❌ 計算門檻時發生錯誤: {e}")
    st.stop()

m2 = m.join(thr, how="left")

# 回測
try:
    bt = backtest_monthly(
        m2,
        hysteresis=hysteresis,
        cooldown_months=cooldown_months,
        trade_cost_bps=trade_cost_bps,
        base_buy_amount=base_buy_amount,
        scale_step=scale_step,
        max_monthly_amount=max_monthly_amount,
    )
except Exception as e:
    st.error(f"❌ 回測時發生錯誤: {e}")
    st.stop()

# 績效指標
perf = calculate_performance_metrics(bt)

# DCA 基準線
dca_equity = benchmark_dca(bt)

# 幣別標題
pair_name = currency_choice.split(" (")[0] if currency_choice != "自訂" else ticker

# ═══════════════════════════════════════════════════════════
# HEADER
# ═══════════════════════════════════════════════════════════

st.title(f"💵 {pair_name} 月頻買賣帶決策工具")
st.caption(
    f"以月頻規則決定何時分批買入、何時分批賣出 | "
    f"資料更新: {_NOW.strftime('%Y-%m-%d %H:%M')}"
)

if perf["min_cash"] < 0:
    st.warning(
        f"⚠️ **資金需求提醒**: 模擬期間最低現金為 **{perf['min_cash']:,.0f}**（負值），"
        f"實際操作需準備至少 **{abs(perf['min_cash']) * 1.2:,.0f}** 資金（含 20% 緩衝）"
    )

# ═══════════════════════════════════════════════════════════
# CURRENT MONTH CARD
# ═══════════════════════════════════════════════════════════

bt_valid = bt.dropna(subset=["equity_twd"])
if bt_valid.empty:
    st.error("❌ 無有效回測資料")
    st.stop()

latest = bt_valid.iloc[-1]

if latest["signal"] == "BUY":
    advice = "**建議：分批買進** 🟢"
    advice_detail = f"本月建議金額 ≈ **{int(latest['buy_amt']):,}**"
    reason = (
        f"匯率 ≤ 買入門檻（{latest['Close']:.2f} ≤ {latest['buy_thr']:.2f}；"
        f"遲滯後 {latest['buy_thr_hys']:.2f}）"
    )
elif latest["signal"] == "SELL":
    advice = "**建議：分批賣出** 🔴"
    advice_detail = f"本月建議金額 ≈ **{int(latest['sell_amt']):,}**"
    reason = (
        f"匯率 ≥ 賣出門檻（{latest['Close']:.2f} ≥ {latest['sell_thr']:.2f}；"
        f"遲滯後 {latest['sell_thr_hys']:.2f}）"
    )
else:
    advice = "**建議：持有 / 觀望** 🟡"
    advice_detail = "暫不交易"
    reason = (
        f"匯率位於買賣帶之間（Close {latest['Close']:.2f}；"
        f"買 {latest['buy_thr_hys']:.2f} / 賣 {latest['sell_thr_hys']:.2f}）"
    )

col1, col2, col3 = st.columns([1.2, 1, 1])
with col1:
    st.subheader("📌 本月決策")
    st.markdown(advice)
    st.markdown(advice_detail)
    st.caption(f"理由：{reason}")

with col2:
    st.metric(
        "💱 月收盤/均價",
        f"{latest['Close']:.2f}",
        delta=f"{latest['Close'] - bt['Close'].iloc[-2]:.2f}" if len(bt) > 1 else None,
    )
    st.metric("💵 持有單位", f"{latest['usd_units']:.2f}")

with col3:
    st.metric("💰 權益估值", f"{latest['equity_twd']:,.0f}")
    st.metric("🏦 現金", f"{latest['cash_twd']:,.0f}", delta_color="off")

st.markdown("---")

# ═══════════════════════════════════════════════════════════
# PERFORMANCE METRICS
# ═══════════════════════════════════════════════════════════

st.subheader("📊 策略績效統計")

col1, col2, col3, col4, col5, col6, col7 = st.columns(7)

with col1:
    st.metric("總交易次數", f"{perf['total_trades']}")
    st.caption(f"買 {perf['buy_trades']} / 賣 {perf['sell_trades']}")

with col2:
    st.metric("最終權益", f"{perf['final_equity']:,.0f}")

with col3:
    if perf["total_invested"] < 0:
        st.metric("總報酬率", f"{perf['total_return'] * 100:.1f}%")
    else:
        st.metric("總報酬率", "N/A")

with col4:
    if perf["annualized_return"] != 0:
        st.metric("年化報酬", f"{perf['annualized_return'] * 100:.1f}%")
    else:
        st.metric("年化報酬", "N/A")

with col5:
    st.metric("最大回撤", f"{perf['max_drawdown'] * 100:.1f}%")

with col6:
    if pd.notna(perf["sharpe"]):
        st.metric("Sharpe", f"{perf['sharpe']:.2f}")
    else:
        st.metric("Sharpe", "N/A")

with col7:
    if pd.notna(perf["sortino"]):
        st.metric("Sortino", f"{perf['sortino']:.2f}")
    else:
        st.metric("Sortino", "N/A")

st.caption(
    f"累計投入: {abs(perf['total_invested']):,.0f} | "
    f"累計賣出: {perf['total_returned']:,.0f}"
)

# ── DCA 對比 ──
dca_final = dca_equity.iloc[-1] if len(dca_equity) > 0 else 0
strategy_final = perf["final_equity"]
if dca_final != 0:
    dca_diff_pct = (strategy_final / dca_final - 1) * 100 if dca_final != 0 else 0
    st.info(
        f"📊 **DCA 對比** — 策略最終權益: **{strategy_final:,.0f}** vs "
        f"DCA 最終權益: **{dca_final:,.0f}** "
        f"({'勝出' if dca_diff_pct > 0 else '落後'} {abs(dca_diff_pct):.1f}%)"
    )

st.markdown("---")

# ═══════════════════════════════════════════════════════════
# CHART 1: Price + Bands + Trades
# ═══════════════════════════════════════════════════════════

fig1 = go.Figure()
fig1.add_trace(go.Scatter(
    x=bt.index, y=bt["Close"],
    name=pair_name, mode="lines",
    line=dict(color="blue", width=2),
))
fig1.add_trace(go.Scatter(
    x=bt.index, y=bt["buy_thr"],
    name="買入門檻", mode="lines",
    line=dict(dash="dot", color="green"),
))
fig1.add_trace(go.Scatter(
    x=bt.index, y=bt["sell_thr"],
    name="賣出門檻", mode="lines",
    line=dict(dash="dot", color="red"),
))
fig1.add_trace(go.Scatter(
    x=bt.index, y=bt["buy_thr_hys"],
    name="買入門檻(含遲滯)", mode="lines",
    line=dict(dash="dash", color="lightgreen", width=1),
    opacity=0.5,
))
fig1.add_trace(go.Scatter(
    x=bt.index, y=bt["sell_thr_hys"],
    name="賣出門檻(含遲滯)", mode="lines",
    line=dict(dash="dash", color="lightcoral", width=1),
    opacity=0.5,
))

buy_pts = bt[bt["signal"] == "BUY"]
sell_pts = bt[bt["signal"] == "SELL"]
fig1.add_trace(go.Scatter(
    x=buy_pts.index, y=buy_pts["Close"],
    mode="markers", name="BUY",
    marker=dict(symbol="triangle-up", size=12, color="green"),
))
fig1.add_trace(go.Scatter(
    x=sell_pts.index, y=sell_pts["Close"],
    mode="markers", name="SELL",
    marker=dict(symbol="triangle-down", size=12, color="red"),
))

fig1.update_layout(
    title="📈 價格走勢 + 買賣帶 + 交易點",
    xaxis_title="日期",
    yaxis_title=currency_label,
    height=520,
    hovermode="x unified",
)
st.plotly_chart(fig1, use_container_width=True)

# ═══════════════════════════════════════════════════════════
# CHART 2: Equity curve + DCA
# ═══════════════════════════════════════════════════════════

fig2 = go.Figure()
fig2.add_trace(go.Scatter(
    x=bt.index, y=bt["equity_twd"],
    name="策略權益", mode="lines",
    fill="tozeroy",
    line=dict(color="purple", width=2),
))
fig2.add_trace(go.Scatter(
    x=dca_equity.index, y=dca_equity.values,
    name="DCA 基準", mode="lines",
    line=dict(color="orange", width=2, dash="dash"),
))
fig2.update_layout(
    title="💎 策略權益曲線 vs DCA 基準",
    xaxis_title="日期",
    yaxis_title="權益",
    height=420,
    hovermode="x unified",
)
st.plotly_chart(fig2, use_container_width=True)

# ═══════════════════════════════════════════════════════════
# CHART 3: Units held
# ═══════════════════════════════════════════════════════════

fig3 = go.Figure()
fig3.add_trace(go.Scatter(
    x=bt.index, y=bt["usd_units"],
    name="持有單位", mode="lines",
    fill="tozeroy",
    line=dict(color="orange", width=2),
))
fig3.update_layout(
    title="💵 持有單位數 (累積)",
    xaxis_title="日期",
    yaxis_title="單位",
    height=320,
    hovermode="x unified",
)
st.plotly_chart(fig3, use_container_width=True)

# ═══════════════════════════════════════════════════════════
# 參數敏感度分析
# ═══════════════════════════════════════════════════════════

if mode == "分位數(滾動)":
    with st.expander("🔬 參數敏感度分析（分位數模式）"):
        st.caption("對買入 / 賣出分位數做網格搜索，觀察最終權益變化")

        col_a, col_b = st.columns(2)
        with col_a:
            sens_low_min = st.number_input("買入分位數下限", value=0.10, step=0.05, format="%.2f")
            sens_low_max = st.number_input("買入分位數上限", value=0.40, step=0.05, format="%.2f")
        with col_b:
            sens_high_min = st.number_input("賣出分位數下限", value=0.60, step=0.05, format="%.2f")
            sens_high_max = st.number_input("賣出分位數上限", value=0.90, step=0.05, format="%.2f")

        if st.button("開始分析"):
            low_range = [round(x, 2) for x in np.arange(sens_low_min, sens_low_max + 0.01, 0.05)]
            high_range = [round(x, 2) for x in np.arange(sens_high_min, sens_high_max + 0.01, 0.05)]

            with st.spinner("🔄 計算中，請稍候..."):
                results = run_sensitivity(
                    m, lookback_years * 12,
                    hysteresis, cooldown_months, trade_cost_bps,
                    base_buy_amount, scale_step, max_monthly_amount,
                    low_range, high_range,
                )

            fig_heat = go.Figure(data=go.Heatmap(
                z=results.values.astype(float),
                x=[str(c) for c in results.columns],
                y=[str(i) for i in results.index],
                colorscale="RdYlGn",
                colorbar=dict(title="最終權益"),
                hoverongaps=False,
            ))
            fig_heat.update_layout(
                title="參數敏感度 — 最終權益",
                xaxis_title="賣出分位數 (high_pct)",
                yaxis_title="買入分位數 (low_pct)",
                height=500,
            )
            st.plotly_chart(fig_heat, use_container_width=True)

# ═══════════════════════════════════════════════════════════
# TABLE: Recent 12 months
# ═══════════════════════════════════════════════════════════

st.subheader("📅 最近 12 個月交易紀錄")
cols = [
    "Close", "buy_thr", "sell_thr", "buy_thr_hys", "sell_thr_hys",
    "signal", "buy_amt", "sell_amt", "usd_units", "cash_twd", "equity_twd",
]
recent_df = bt[cols].tail(12).round(2)
recent_df.index = recent_df.index.strftime("%Y-%m")
st.dataframe(recent_df, use_container_width=True)

# ═══════════════════════════════════════════════════════════
# DOWNLOAD
# ═══════════════════════════════════════════════════════════

st.markdown("---")
st.subheader("💾 匯出完整資料")
csv = bt.to_csv(index=True).encode("utf-8-sig")
st.download_button(
    label="📥 下載 CSV",
    data=csv,
    file_name=f"fx_bands_{ticker}_{_NOW.strftime('%Y%m%d')}.csv",
    mime="text/csv",
)

# ═══════════════════════════════════════════════════════════
# FOOTER
# ═══════════════════════════════════════════════════════════

st.markdown("---")
st.markdown("""
### 📝 使用說明

**資料來源**：Yahoo Finance (`yfinance`)

**關鍵概念**：
- **遲滯 (Hysteresis)**：避免價格在門檻附近反覆震盪導致頻繁交易
- **冷卻期**：每次交易後需等待 N 個月才能再次交易
- **分級金額**：距離門檻越遠，交易金額越大（最高受單月上限限制）
- **交易成本**：以基點 (bps) 表示，10 bps = 0.1%

**風險提示**：
- ⚠️ 此工具僅供研究與教育用途，**非投資建議**
- ⚠️ 歷史績效不代表未來表現
- ⚠️ 實際交易需考慮滑價、匯率波動、稅務等因素
""")

st.caption(f"fx-bands v1.0.0 | {_NOW.strftime('%Y-%m-%d %H:%M:%S')}")
