# CLAUDE.md — fx-bands 開發指引

## 專案概覽

外匯月頻買賣帶回測與決策工具。單檔 Streamlit app (`fx_bands_app.py`)，無額外模組。

## 技術棧

- Python 3.12+, UV 管理環境
- Streamlit (UI), yfinance (資料), Pandas/NumPy (運算), Plotly (圖表)

## 檔案結構

```
fx_bands_app.py   — 全部程式碼（函式 + Streamlit UI）
pyproject.toml    — UV 專案定義
requirements.txt  — Streamlit Cloud 部署用（由 uv export 產生）
.streamlit/       — Streamlit config
```

## 程式架構 (fx_bands_app.py)

1. **Helpers** — `load_price()`, `to_monthly()`, `rolling_percentile()`, `compute_thresholds()`
2. **Backtest** — `backtest_monthly()`, `calc_trade_amounts_vectorized()`
3. **Metrics** — `calculate_performance_metrics()`, `benchmark_dca()`
4. **UI constants** — `CURRENCY_PRESETS`, `PRESETS`
5. **頁面切換** — sidebar radio 切換「決策工具」/「使用說明」，說明頁以 `st.stop()` 短路
6. **Sidebar** — 所有使用者控制項（幣別、模式、參數）
7. **Main** — 資料載入 → 回測 → 圖表 → 表格 → 匯出

## Coding Style

- 繁體中文 UI 文字與 docstring
- 英文變數名、函式名（snake_case）
- Type hints（`from __future__ import annotations`）
- `raise ValueError` 而非 `assert` 做參數驗證
- 向量化運算優先（pandas/numpy），避免 iterrows
- `st.sidebar.*` 統一放 sidebar 控制項

## 常用指令

```bash
uv run streamlit run fx_bands_app.py   # 啟動 app
uv lock                                 # 更新 lock file
uv export --no-hashes --no-dev > requirements.txt  # 更新部署用 requirements
```

## 注意事項

- pandas resample 使用 `"ME"` (month-end) 而非已棄用的 `"M"`
- yfinance 可能回傳 MultiIndex columns，在 `load_price()` 統一處理
- `datetime.now()` 在 app 頂部統一取一次，存為 `_NOW`
