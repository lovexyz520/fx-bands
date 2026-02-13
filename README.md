# fx-bands v1.0.0

外匯月頻「買賣帶」回測與決策工具，支援多幣別，以 Streamlit 打造。

[![Python](https://img.shields.io/badge/Python-3.12+-blue.svg)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.54+-red.svg)](https://streamlit.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## 功能概覽

- **三種策略模式** — 分位數(滾動) / Bollinger(月線) / 固定門檻
- **多幣別支援** — TWD, EUR, GBP, JPY, AUD, CNY 等快速切換，或自訂代碼
- **完整回測引擎** — 遲滯、冷卻期、分級金額、交易成本
- **DCA 基準線對比** — 與定期定額策略比較
- **風險調整指標** — Sharpe Ratio / Sortino Ratio
- **參數敏感度分析** — 網格搜索 + Plotly 熱力圖
- **快速配置方案** — 保守 / 平衡 / 積極一鍵套用
- **內建使用說明頁** — 所有參數與指標的詳細解說，側邊欄一鍵切換
- **CSV 匯出** — 完整回測紀錄下載

---

## 快速開始

### 使用 UV（推薦）

```bash
# 安裝 UV（如尚未安裝）
# https://docs.astral.sh/uv/getting-started/installation/

# Clone & 啟動
git clone https://github.com/<your-username>/fx-bands.git
cd fx-bands
uv run streamlit run fx_bands_app.py
```

UV 會自動建立虛擬環境、安裝相依套件並啟動 app。

### 使用 pip

```bash
pip install -r requirements.txt
streamlit run fx_bands_app.py
```

開啟瀏覽器前往 `http://localhost:8501`。

---

## 部署到 Streamlit Cloud

1. Fork 或 push 本專案到 GitHub
2. 前往 [share.streamlit.io](https://share.streamlit.io/)
3. 選擇此 repo，主檔案填 `fx_bands_app.py`
4. 點 Deploy — Streamlit Cloud 會自動讀取 `requirements.txt`

---

## 專案結構

```
fx-bands/
├── .gitignore
├── .python-version
├── .streamlit/
│   └── config.toml
├── pyproject.toml
├── uv.lock
├── requirements.txt       ← Streamlit Cloud 用
├── LICENSE
├── README.md
├── CLAUDE.md
└── fx_bands_app.py        ← 主程式
```

---

## 使用說明

### 頁面切換

側邊欄頂部可切換兩個頁面：
- **💵 決策工具** — 主功能（回測、圖表、決策建議）
- **📖 使用說明** — 所有參數與指標的詳細說明

### 側邊欄控制項（決策工具頁）

| 區塊 | 說明 |
|------|------|
| 幣別選擇 | 快速選單或自訂 yfinance 代碼 |
| 快速配置 | 保守 / 平衡 / 積極 預設方案 |
| 資料與頻率 | 起始日期、月資料種類 |
| 買賣帶模式 | 分位數 / Bollinger / 固定門檻 |
| 交易規則 | 遲滯、冷卻期、交易成本 |
| 金額與分級 | 基準金額、步距、上限 |

### 本月決策

頁面頂部顯示當前月份建議：
- 🟢 **BUY** — 匯率低於買入門檻，建議分批買進
- 🔴 **SELL** — 匯率高於賣出門檻，建議分批賣出
- 🟡 **HOLD** — 匯率在帶內，持有觀望

### 績效統計

包含交易次數、最終權益、總報酬率、年化報酬、最大回撤、Sharpe/Sortino Ratio，以及 DCA 基準對比。

---

## 風險警示

- 本工具僅供**研究與教育用途**，非投資建議
- 歷史績效不代表未來表現
- 實際交易需考慮滑價、稅務、資金成本等因素
- 建議小額驗證後再逐步放大規模

---

## Roadmap

- [ ] 多時間框架（週頻 / 季頻）
- [ ] 組合多幣別投資組合
- [ ] 自動推播通知（LINE / Telegram）
- [ ] 機器學習訊號增強

---

## 授權

[MIT License](LICENSE)
