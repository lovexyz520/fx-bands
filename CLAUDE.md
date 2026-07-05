# CLAUDE.md — fx-bands 開發指引

## 專案概覽

外匯月頻買賣帶回測與決策工具。核心邏輯（`fx_core.py`）與 Streamlit UI
（`fx_bands_app.py`）分離，讓每月訊號腳本與測試可重用核心。

## 技術棧

- Python 3.12+, UV 管理環境
- Streamlit (UI), yfinance (資料), Pandas/NumPy (運算), Plotly (圖表)
- pytest（dev group）

## 檔案結構

```
fx_core.py                — 核心邏輯：常數、資料載入、門檻、回測、指標、DCA、敏感度、walk-forward（無 Streamlit 依賴）
fx_bands_app.py           — Streamlit UI（說明頁、sidebar、圖表、匯出）
scripts/monthly_signal.py — 每月訊號腳本（GitHub Actions 用，參數走環境變數）
.github/workflows/monthly-signal.yml — 每月 1 日排程，BUY/SELL 時開 issue
tests/test_fx_core.py     — 單元測試（合成資料，不連網）
pyproject.toml            — UV 專案定義（dev group: pytest）
requirements.txt          — Streamlit Cloud 部署用（由 uv export 產生）
.streamlit/               — Streamlit config
```

## 程式架構

**fx_core.py**（禁止 import streamlit）：
1. `CURRENCY_PRESETS`, `PRESETS` — 幣別與策略預設
2. `load_price()`, `filter_bad_ticks()`, `to_monthly()` — 資料載入與壞點過濾
3. `rolling_percentile()`, `compute_thresholds()` — 門檻計算
4. `backtest_monthly()`, `calc_trade_amounts_vectorized()` — 回測引擎
5. `calculate_performance_metrics()`, `benchmark_dca()` — 績效指標
6. `get_risk_level()`, `run_sensitivity()`, `walk_forward_validate()` — 風險與驗證

**fx_bands_app.py**：
1. 頁面切換 — sidebar radio 切換「決策工具」/「使用說明」，說明頁以 `st.stop()` 短路
2. `load_price_cached()` — 包 `core.load_price` 加 `st.cache_data`
3. Query params — `_qp()` 讀取 URL 參數覆蓋預設值（分享連結功能）
4. Sidebar — 所有使用者控制項（幣別、模式、交易規則、利差、金額、分享）
5. Main — 資料載入 → 回測 → 決策卡 → 指標 → 圖表 → 敏感度/walk-forward → 表格 → 匯出

## 會計模型（v1.1.0+，勿回退）

- 權益 = 帳戶現金（賣出所得，可再投入）+ 持倉市值，恆非負
- 買入優先動用帳戶現金，不足部分計為外部投入（`contribution_twd` / `invested_cum_twd`）
- 總報酬率以累計外部投入為基準；回撤用「權益 ÷ 累計投入」淨值比；Sharpe 用現金流調整後月報酬
- 遲滯與分級步距為**百分比制**（`hysteresis_pct` / `scale_step_pct`），跨幣別意義一致
- 利差：`local_rate_pct`（本幣現金）/ `fx_rate_pct`（外幣部位），幾何月利率每月複利
- DCA 基準有前視（用策略最終總投入均分），UI 已註明僅供對照

## Coding Style

- 繁體中文 UI 文字與 docstring
- 英文變數名、函式名（snake_case）
- Type hints（`from __future__ import annotations`）
- `raise ValueError` 而非 `assert` 做參數驗證
- 向量化運算優先（pandas/numpy），避免 iterrows（冷卻期與逐月模擬除外）
- `st.sidebar.*` 統一放 sidebar 控制項
- `use_container_width` 已棄用 → 用 `width="stretch"`

## 常用指令

```bash
uv run streamlit run fx_bands_app.py   # 啟動 app
uv run pytest                           # 單元測試
uv run python scripts/monthly_signal.py # 手動跑月訊號
uv lock                                 # 更新 lock file
uv export --no-hashes --no-dev > requirements.txt  # 更新部署用 requirements
```

## 注意事項

- pandas resample 使用 `"ME"` (month-end) 而非已棄用的 `"M"`
- yfinance 可能回傳 MultiIndex columns，在 `fx_core.load_price()` 統一處理
- `datetime.now()` 在 app 頂部統一取一次，存為 `_NOW`
- 版本號集中在 `fx_core.__version__`（pyproject.toml 同步更新）
- 修改核心邏輯後務必跑 `uv run pytest`，UI 接線可用 Streamlit AppTest 驗證
