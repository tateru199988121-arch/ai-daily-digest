# AI 每日日報（AI Daily Digest）

> 完全免費、零資料庫、每 30 分鐘全自動更新的繁體中文 AI 即時情報網站。  
> 🌐 **線上網站**：https://aidailycast.com/

## 系統特色

- **26 個全球免費 AI 資訊來源**：涵蓋 OpenAI、Google DeepMind、Google AI、Microsoft AI / Research、Meta Engineering ML、NVIDIA Blog / Developer、AWS ML、Hugging Face Blog / Daily Papers / Trending Models、Mistral、PyTorch、UC Berkeley BAIR、GitHub 熱門 AI 專案、Hacker News、Simon Willison、MIT Tech Review、TechCrunch、The Verge、WIRED、Ars Technica、iThome、科技新報與 INSIDE。
- **每 30 分鐘增量更新＋每日 07:00 出刊日報**：只對新增 URL 呼叫 LLM 進行繁體中文摘要、分類與 1–10 重要度評分，大幅節省 Token 與成本。
- **嚴格 5 層單向分層架構**：由 Python AST 測試強制檢查模組依賴邊界，核心業務邏輯零外部 I/O。
- **LLM 只做語言、規則全由程式決定**：時區切分（`Asia/Taipei` 半開區間）、URL 正規化去重、上升關鍵字統計門檻、來源上限與 `Decimal` 預算護欄皆為 100% 確定性程式。
- **零依賴靜態前端**：無外部 CDN，提供即時全文搜尋、來源與分類篩選、瀏覽器 `localStorage` 個人關鍵字追蹤與收藏書籤、XSS 完整跳脫與 60fps 原生 Canvas 互動光場。

## 系統架構

```text
sources/ (26 來源隔離採集)
   ↓
core/    (純邏輯確定性核心：URL 去重、時區窗、上升關鍵字、同事件合併、Decimal 預算)
   ↓
llm/     (受控語意摘要：Gemini API / 本機 agy，失敗絕不覆寫原檔)
   ↓
cli/     (30 分鐘增量快訊 + 07:00 每日日報 + tempfile/os.replace 原子寫入)
   ↓
site_builder/ (純讀取 JSON 產出靜態 HTML/CSS/JS -> GitHub Pages)
```

## 線上自動化保護機制

- **測試失敗自動回退**：`.github/workflows/auto-update.yml` 執行前會透過 `.github/scripts/use_good_code.sh` 跑單元測試；若最新程式未通過，會自動改用前一個通過測試的正常版本產出節目與日報（不動 `output/`、`.github/` 與 git index），同時 `.github/workflows/code-check.yml` 會在推送程式到 `main` 時立即檢查並通知。
- **每日 08:00 節目健康檢查**：每天台灣時間 08:00–08:59（或 08:00 後的排程執行），`daily-check` job 會透過 `cli/health_check.py`（純標準庫）檢查四國 Podcast feed、音檔大小、長度與標題語言，以及當日日報 JSON 與網頁分數；異常時以失敗結束並寄出告警通知（亦可在 `workflow_dispatch` 勾選 `test_alert=true` 測試通知）。

## 本機開發與測試

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

詳細架構設計與工程權衡請見 [docs/作品集架構說明.md](docs/作品集架構說明.md)。
