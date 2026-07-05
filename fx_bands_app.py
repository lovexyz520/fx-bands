from __future__ import annotations

# fx-bands v1.2.0 — 外匯月頻「買賣帶」回測與決策工具（UI 層）
# 核心邏輯在 fx_core.py；執行：uv run streamlit run fx_bands_app.py

import numpy as np
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from datetime import date, datetime

import fx_core as core
from fx_core import CURRENCY_PRESETS, PRESETS

_NOW = datetime.now()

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
| **遲滯 % (Hysteresis)** | 以門檻的百分比把買入門檻往下推、賣出門檻往上推。例如 1% 表示價格要比買入門檻再低 1% 才觸發。百分比制在不同幣別（台幣 31、歐元 1.08、日圓 150）下意義一致。值越大越不容易觸發 |
| **冷卻期(月)** | 每次交易後強制等待 N 個月才允許下一次交易。防止短期內密集進出 |
| **買賣點差 (bps)** | 銀行買價與賣價的差距，以基點表示，買賣各負擔一半。例：20 bps 點差 = 買入多付 0.1%、賣出少收 0.1% |
| **單邊手續費 (bps)** | 每次買或賣額外收取的費用。實際單邊成本 = 手續費 + 點差 ÷ 2 |
""")

    st.markdown("---")
    st.header("三、利差（Carry）")

    st.markdown("""
持有外幣通常有存款利息，留在本幣也有利息，兩者的差距（利差）對長期報酬影響很大：

| 參數 | 說明 |
|------|------|
| **本幣現金年利率 %** | 帳戶中的本幣現金（賣出所得）按此利率每月複利 |
| **外幣存款年利率 %** | 持有的外幣部位按此利率每月複利（利息滾入單位數） |

例如 2023–2024 年美元定存約 5%、台幣約 1.5%，3.5% 的利差長期持有影響可觀。預設皆為 0（不計息）。
""")

    st.markdown("---")
    st.header("四、金額與分級")

    st.markdown("""
觸發買入或賣出時，交易金額依「偏離門檻的程度」分級放大：

| 參數 | 說明 |
|------|------|
| **基準每月金額** | 觸發訊號時的最低交易金額 |
| **分級步距 %** | 價格每偏離門檻多少 %，金額就多乘一倍。步距越小加碼越快，越大加碼越慢 |
| **單月金額上限** | 不管偏離多遠，單月最多交易這個金額，封頂保護 |
""")

    st.markdown("""
**範例**（基準 1,000、步距 1%、上限 5,000）：

| 偏離門檻 | 倍數 | 實際金額 |
|----------|------|----------|
| 0.5% | 1× | 1,000 |
| 1.2% | 2× | 2,000 |
| 2.5% | 3× | 3,000 |
| 6.0% | 7×（觸及上限） | 5,000 |
""")

    st.markdown("---")
    st.header("五、績效指標")

    st.markdown("""
| 指標 | 說明 |
|------|------|
| **權益** | 帳戶現金（賣出所得）+ 持倉市值。買入優先動用帳戶現金，不足的部分才計為「外部投入」 |
| **總報酬率** | (最終權益 ÷ 累計外部投入 − 1) × 100% |
| **年化報酬** | 總報酬率換算成每年的複合成長率（自首次投入起算） |
| **最大回撤** | 以「權益 ÷ 累計投入」的淨值比計算高點回落幅度，排除投入金流造成的假性波動 |
| **Sharpe Ratio** | (月均超額報酬 ÷ 月報酬標準差) × √12。月報酬已先扣除當月外部投入（現金流調整）。越高越好 |
| **Sortino Ratio** | 與 Sharpe 類似，但只計算下行波動（虧損），對正向波動不扣分。越高越好 |
| **DCA 對比** | 事後將策略的累計投入平均分配到每月定期定額買入（同樣計外幣利息），比較最終權益。含前視偏差，僅供對照 |
""")

    st.markdown("---")
    st.header("六、風險等級")

    st.markdown("""
系統根據參數組合自動評估風險：

| 條件 | 風險加分 |
|------|----------|
| 單月金額上限 > 3,000 | +2 |
| 冷卻期 < 2 個月 | +1 |
| 遲滯 < 0.5% | +1 |
| 使用固定門檻模式 | +1 |

- 🟢 **低風險**（0-1 分）：保守策略，適合長期持有
- 🟡 **中風險**（2-3 分）：適度交易，建議保留足夠現金緩衝
- 🔴 **高風險**（4+ 分）：交易頻繁且金額較大，需要充足資金
""")

    st.markdown("---")
    st.header("七、快速配置方案")

    st.markdown("""
| 方案 | 模式 | 特色 |
|------|------|------|
| **保守型** | 分位數(滾動) | 低分位 15% / 高分位 85%，冷卻 3 個月，月上限 2,000 |
| **平衡型** | 分位數(滾動) | 低分位 20% / 高分位 80%，冷卻 2 個月，月上限 4,000 |
| **積極型** | Bollinger(月線) | k=1.0（窄帶），冷卻 1 個月，月上限 8,000 |

選擇後仍可在各參數欄位自行微調。
""")

    st.markdown("---")
    st.header("八、樣本外驗證（Walk-Forward）")

    st.markdown("""
把歷史切成「訓練段」與「測試段」兩部分：

1. 在**訓練段**用網格搜索挑出總報酬率最高的分位數參數
2. 拿這組參數到**測試段**（訓練時完全沒看過的資料）驗證
3. 同時把你目前使用的參數也在兩段各跑一次，方便對照

**判讀**：若訓練段表現很好、測試段大幅退化，代表參數是「貼合歷史」而非「真的穩健」，
不宜直接照抄網格挑出的最佳參數；應選擇兩段表現皆穩定的參數區域。
""")

    st.markdown("---")
    st.caption("⚠️ 本工具僅供研究與教育用途，非投資建議。歷史績效不代表未來表現。")
    st.stop()

# ── UI 層 helpers ────────────────────────────────────────


@st.cache_data(ttl=3600, show_spinner=False)
def load_price_cached(ticker: str, start: str) -> pd.DataFrame:
    """下載價格資料，帶 1 小時快取（核心邏輯在 fx_core.load_price）"""
    try:
        return core.load_price(ticker, start)
    except Exception as e:
        st.error(f"資料下載失敗: {e}")
        return pd.DataFrame()


qp = st.query_params


def _qp(key: str, cast, default):
    """從 URL query string 讀取參數（分享連結用），失敗回傳預設值"""
    if key in qp:
        try:
            return cast(qp[key])
        except (ValueError, TypeError):
            return default
    return default


# ═══════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════

st.sidebar.header("參數設定")

# ── 幣別選擇 ──
st.sidebar.markdown("**💱 幣別選擇**")
_cur_keys = list(CURRENCY_PRESETS.keys())
_cur_default = _qp("cur", str, _cur_keys[0])
currency_choice = st.sidebar.selectbox(
    "幣別", _cur_keys,
    index=_cur_keys.index(_cur_default) if _cur_default in _cur_keys else 0,
)
cur = CURRENCY_PRESETS[currency_choice]

if currency_choice == "自訂":
    ticker = st.sidebar.text_input("匯率代碼 (yfinance)", value=_qp("ticker", str, "TWD=X"), help="例：TWD=X, EURUSD=X")
    currency_label = st.sidebar.text_input("Y 軸標籤", value=_qp("label", str, "TWD / 1 USD"))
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

# URL 分享參數覆蓋預設方案（分享連結固定用「自訂」方案 + 明碼參數）
_QP_NUM_KEYS: dict[str, type] = {
    "lookback_years": int, "low_pct": float, "high_pct": float,
    "boll_win": int, "boll_k": float, "fixed_buy": float, "fixed_sell": float,
    "hysteresis_pct": float, "cooldown_months": int,
    "spread_bps": int, "fee_bps": int,
    "base_buy_amount": int, "scale_step_pct": float, "max_monthly_amount": int,
    "local_rate_pct": float, "fx_rate_pct": float,
}
_qp_over: dict = {}
for _k, _cast in _QP_NUM_KEYS.items():
    if _k in qp:
        try:
            _qp_over[_k] = _cast(float(qp[_k]))
        except (ValueError, TypeError):
            pass

preset = {**PRESETS.get(preset_choice, {}), **_qp_over}

# ── 資料設定 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**📊 資料與頻率**")
start_date = st.sidebar.date_input(
    "起始日期", value=_qp("start", date.fromisoformat, date(2010, 1, 1)), format="YYYY-MM-DD"
)
_agg_index = 1 if _qp("agg", str, "last") == "mean" else 0
agg_method = st.sidebar.selectbox("月資料種類", options=["月收盤(last)", "月平均(mean)"], index=_agg_index)
use_mean = agg_method.endswith("mean)")

# ── 策略模式 ──
st.sidebar.markdown("---")
_modes = ["分位數(滾動)", "Bollinger(月線)", "固定門檻"]
_mode_default = qp.get("mode", preset.get("mode", "分位數(滾動)"))
if _mode_default not in _modes:
    _mode_default = "分位數(滾動)"
mode = st.sidebar.selectbox("買賣帶模式", _modes, index=_modes.index(_mode_default))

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
        value=float(preset.get("fixed_buy", fixed_buy_default)),
        step=0.1,
        format="%.2f",
    )
    fixed_sell = st.sidebar.number_input(
        "固定賣出門檻 (≥此價賣)",
        value=float(preset.get("fixed_sell", fixed_sell_default)),
        step=0.1,
        format="%.2f",
    )
    if fixed_buy >= fixed_sell:
        st.sidebar.error("❌ 買入門檻必須小於賣出門檻！")
        st.stop()

# ── 交易規則 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**⚙️ 交易規則**")
hysteresis_pct = st.sidebar.number_input(
    "遲滯 % (避免來回踩線)",
    value=float(preset.get("hysteresis_pct", 1.0)),
    step=0.1,
    format="%.1f",
    min_value=0.0,
)
cooldown_months = st.sidebar.slider(
    "交易冷卻期(月)", 1, 6, preset.get("cooldown_months", 2)
)
spread_bps = st.sidebar.slider("買賣點差 (bps)", 0, 100, preset.get("spread_bps", 20))
fee_bps = st.sidebar.slider("單邊手續費 (bps)", 0, 50, preset.get("fee_bps", 0))
trade_cost_bps = fee_bps + spread_bps / 2  # 單邊有效成本
st.sidebar.caption(f"單邊有效成本 ≈ {trade_cost_bps:.0f} bps（手續費 + 點差÷2）")

# ── 利差 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**🏦 利差 (Carry)**")
local_rate_pct = st.sidebar.number_input(
    "本幣現金年利率 %",
    value=float(preset.get("local_rate_pct", 0.0)),
    step=0.25, format="%.2f", min_value=-10.0, max_value=50.0,
    help="帳戶中本幣現金（賣出所得）的年利率，每月複利",
)
fx_rate_pct = st.sidebar.number_input(
    "外幣存款年利率 %",
    value=float(preset.get("fx_rate_pct", 0.0)),
    step=0.25, format="%.2f", min_value=-10.0, max_value=50.0,
    help="持有外幣部位的存款年利率，利息滾入單位數",
)

# ── 金額設定 ──
st.sidebar.markdown("---")
st.sidebar.markdown("**💰 金額與分級**")
base_buy_amount = st.sidebar.number_input(
    "基準每月金額",
    value=preset.get("base_buy_amount", 1000),
    step=100,
    min_value=100,
)
scale_step_pct = st.sidebar.number_input(
    "分級步距 % (每偏離門檻多少%加1倍)",
    value=float(preset.get("scale_step_pct", 1.5)),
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
    "hysteresis_pct": hysteresis_pct,
}
risk_level, risk_desc = core.get_risk_level(params_dict)
st.sidebar.markdown("---")
st.sidebar.markdown(f"**風險等級**: {risk_level}")
st.sidebar.caption(risk_desc)

# ── 分享連結 ──
st.sidebar.markdown("---")
if st.sidebar.button("🔗 產生分享連結"):
    _share: dict[str, str] = {
        "cur": currency_choice,
        "start": str(start_date),
        "agg": "mean" if use_mean else "last",
        "mode": mode,
        "hysteresis_pct": f"{hysteresis_pct:g}",
        "cooldown_months": str(cooldown_months),
        "spread_bps": str(spread_bps),
        "fee_bps": str(fee_bps),
        "base_buy_amount": str(base_buy_amount),
        "scale_step_pct": f"{scale_step_pct:g}",
        "max_monthly_amount": str(max_monthly_amount),
        "local_rate_pct": f"{local_rate_pct:g}",
        "fx_rate_pct": f"{fx_rate_pct:g}",
    }
    if currency_choice == "自訂":
        _share["ticker"] = ticker
        _share["label"] = currency_label
    if mode == "分位數(滾動)":
        _share |= {"lookback_years": str(lookback_years), "low_pct": f"{low_pct:g}", "high_pct": f"{high_pct:g}"}
    elif mode == "Bollinger(月線)":
        _share |= {"boll_win": str(boll_win), "boll_k": f"{boll_k:g}"}
    else:
        _share |= {"fixed_buy": f"{fixed_buy:g}", "fixed_sell": f"{fixed_sell:g}"}
    st.query_params.clear()
    st.query_params.update(_share)
    st.sidebar.success("參數已寫入網址列，複製瀏覽器網址即可分享")
st.sidebar.caption("提示：網址帶參數時會覆蓋預設值；清除網址參數可回復預設")

# ═══════════════════════════════════════════════════════════
# LOAD & PREP DATA
# ═══════════════════════════════════════════════════════════

with st.spinner("📥 下載資料中..."):
    df_daily = load_price_cached(ticker, str(start_date))

if df_daily.empty:
    st.error("❌ 下載不到資料，請檢查代碼或日期。")
    st.stop()

m = core.to_monthly(df_daily, method="mean" if use_mean else "last")

if m.empty:
    st.error("❌ 月資料為空，請調整起始日期。")
    st.stop()

# 檢查月資料連續性（缺月）
expected_months = (
    (m.index[-1].year - m.index[0].year) * 12
    + (m.index[-1].month - m.index[0].month) + 1
)
if len(m) < expected_months * 0.95:
    st.warning(f"⚠️ 月資料有缺漏（{len(m)}/{expected_months} 個月），結果可能不可靠")

# 計算門檻
try:
    if mode == "分位數(滾動)":
        thr = core.compute_thresholds(
            m["Close"], mode,
            lookback_months=lookback_years * 12,
            low_pct=low_pct, high_pct=high_pct,
        )
    elif mode == "Bollinger(月線)":
        thr = core.compute_thresholds(
            m["Close"], mode,
            boll_win=boll_win, boll_k=boll_k,
        )
    else:
        thr = core.compute_thresholds(
            m["Close"], mode,
            fixed_buy=fixed_buy, fixed_sell=fixed_sell,
        )
except Exception as e:
    st.error(f"❌ 計算門檻時發生錯誤: {e}")
    st.stop()

m2 = m.join(thr, how="left")

# 回測
try:
    bt = core.backtest_monthly(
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
except Exception as e:
    st.error(f"❌ 回測時發生錯誤: {e}")
    st.stop()

# 績效指標
perf = core.calculate_performance_metrics(bt)

# DCA 基準線（同樣計外幣利息，公平對比）
dca_equity = core.benchmark_dca(bt, fx_rate_pct=fx_rate_pct)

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

if perf["total_invested"] > 0:
    st.info(
        f"💰 **資金需求**: 模擬期間累計外部投入 **{perf['total_invested']:,.0f}**"
        f"（單月最高 **{perf['max_monthly_contribution']:,.0f}**），"
        f"實際操作建議準備約 **{perf['total_invested'] * 1.2:,.0f}**（含 20% 緩衝）"
    )

# ═══════════════════════════════════════════════════════════
# CURRENT MONTH CARD
# ═══════════════════════════════════════════════════════════

bt_valid = bt.dropna(subset=["equity_twd"])
if bt_valid.empty:
    st.error("❌ 無有效回測資料")
    st.stop()

latest = bt_valid.iloc[-1]

# 最後一根月線若為當月，資料尚未完整（僅含到最近交易日）
_last_bar = bt_valid.index[-1]
if (_last_bar.year, _last_bar.month) == (_NOW.year, _NOW.month) and _NOW.day < _last_bar.day:
    st.warning(
        "⚠️ 本月尚未結束，最後一根月線僅含到最近交易日的資料，"
        "月底前訊號與建議金額仍可能改變。"
    )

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
        delta=f"{latest['Close'] - bt_valid['Close'].iloc[-2]:.2f}" if len(bt_valid) > 1 else None,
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
    if perf["total_invested"] > 0:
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
    f"累計外部投入: {perf['total_invested']:,.0f} | "
    f"累計買入成本: {perf['total_buy_cost']:,.0f} | "
    f"累計賣出所得: {perf['total_sell_proceeds']:,.0f}"
)

# ── DCA 對比 ──
dca_final = dca_equity.iloc[-1] if len(dca_equity) > 0 else 0
strategy_final = perf["final_equity"]
if dca_final > 0:
    dca_diff_pct = (strategy_final / dca_final - 1) * 100
    st.info(
        f"📊 **DCA 對比** — 策略最終權益: **{strategy_final:,.0f}** vs "
        f"DCA 最終權益: **{dca_final:,.0f}** "
        f"({'勝出' if dca_diff_pct > 0 else '落後'} {abs(dca_diff_pct):.1f}%)"
        f"｜DCA 以策略總投入均分至每月（含前視），僅供事後對照"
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
st.plotly_chart(fig1, width="stretch")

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
st.plotly_chart(fig2, width="stretch")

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
st.plotly_chart(fig3, width="stretch")

# ═══════════════════════════════════════════════════════════
# 參數敏感度分析
# ═══════════════════════════════════════════════════════════

if mode == "分位數(滾動)":
    with st.expander("🔬 參數敏感度分析（分位數模式）"):
        st.caption("對買入 / 賣出分位數做網格搜索，觀察總報酬率變化（各組合投入不同，故比報酬率）")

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
                results = core.run_sensitivity(
                    m, lookback_years * 12,
                    hysteresis_pct, cooldown_months, trade_cost_bps,
                    base_buy_amount, scale_step_pct, max_monthly_amount,
                    low_range, high_range,
                    local_rate_pct=local_rate_pct,
                    fx_rate_pct=fx_rate_pct,
                )

            fig_heat = go.Figure(data=go.Heatmap(
                z=results.values.astype(float),
                x=[str(c) for c in results.columns],
                y=[str(i) for i in results.index],
                colorscale="RdYlGn",
                colorbar=dict(title="總報酬率 (%)"),
                hoverongaps=False,
            ))
            fig_heat.update_layout(
                title="參數敏感度 — 總報酬率 (%)",
                xaxis_title="賣出分位數 (high_pct)",
                yaxis_title="買入分位數 (low_pct)",
                height=500,
            )
            st.plotly_chart(fig_heat, width="stretch")

# ═══════════════════════════════════════════════════════════
# 樣本外驗證（Walk-Forward）
# ═══════════════════════════════════════════════════════════

if mode == "分位數(滾動)":
    with st.expander("🧪 樣本外驗證（Walk-Forward）"):
        st.caption("訓練段挑最佳參數 → 測試段驗證，並與目前參數對照，評估過擬合風險")

        train_frac = st.slider("訓練段比例", 0.5, 0.9, 0.7, step=0.05)

        if st.button("開始驗證"):
            wf_low_range = [round(x, 2) for x in np.arange(0.10, 0.41, 0.05)]
            wf_high_range = [round(x, 2) for x in np.arange(0.60, 0.91, 0.05)]
            try:
                with st.spinner("🔄 計算中，請稍候..."):
                    wf = core.walk_forward_validate(
                        m, lookback_years * 12,
                        wf_low_range, wf_high_range,
                        low_pct, high_pct, train_frac,
                        hysteresis_pct=hysteresis_pct,
                        cooldown_months=cooldown_months,
                        trade_cost_bps=trade_cost_bps,
                        base_buy_amount=base_buy_amount,
                        scale_step_pct=scale_step_pct,
                        max_monthly_amount=max_monthly_amount,
                        local_rate_pct=local_rate_pct,
                        fx_rate_pct=fx_rate_pct,
                    )
            except ValueError as e:
                st.error(f"❌ {e}")
            else:
                st.markdown(
                    f"**分段點**: {wf['split_date']:%Y-%m}"
                    f"（前 {train_frac:.0%} 訓練 / 後 {1 - train_frac:.0%} 測試）"
                )
                res_df = pd.DataFrame(
                    {
                        "訓練段報酬": [wf["best_train_return"], wf["current_train_return"]],
                        "測試段報酬": [wf["best_test_return"], wf["current_test_return"]],
                    },
                    index=[
                        f"訓練段最佳 (low={wf['best_low']:.2f}, high={wf['best_high']:.2f})",
                        f"目前參數 (low={low_pct:.2f}, high={high_pct:.2f})",
                    ],
                )
                st.dataframe(
                    res_df.map(lambda v: f"{v:.1%}" if pd.notna(v) else "N/A"),
                    width="stretch",
                )
                _btr, _bte = wf["best_train_return"], wf["best_test_return"]
                if pd.isna(_bte):
                    st.warning("⚠️ 測試段無有效交易，無法判讀（可嘗試拉長資料期間或降低訓練段比例）")
                elif _btr > 0 and _bte < _btr * 0.3:
                    st.warning(
                        "⚠️ 訓練段最佳參數在測試段大幅退化，網格挑出的參數可能過擬合；"
                        "建議選擇兩段表現皆穩定的參數，而非照抄訓練段最佳值。"
                    )
                else:
                    st.success("✅ 訓練段最佳參數在測試段仍維持相近表現，穩健性尚可。")

# ═══════════════════════════════════════════════════════════
# TABLE: Recent 12 months
# ═══════════════════════════════════════════════════════════

st.subheader("📅 最近 12 個月交易紀錄")
cols = [
    "Close", "buy_thr", "sell_thr", "buy_thr_hys", "sell_thr_hys",
    "signal", "buy_amt", "sell_amt", "contribution_twd",
    "usd_units", "cash_twd", "equity_twd",
]
recent_df = bt[cols].tail(12).round(2)
recent_df.index = recent_df.index.strftime("%Y-%m")
st.dataframe(recent_df, width="stretch")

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
st.caption("資料來源：Yahoo Finance (yfinance)｜參數與指標詳細說明請見側欄「📖 使用說明」頁")
st.caption(
    "⚠️ 本工具僅供研究與教育用途，非投資建議；歷史績效不代表未來表現，"
    "實際交易需考慮滑價、稅務等因素。"
)
st.caption(f"fx-bands v{core.__version__} | {_NOW.strftime('%Y-%m-%d %H:%M:%S')}")
