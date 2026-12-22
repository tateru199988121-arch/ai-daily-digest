# AI 每日日報（AI Daily Digest）

> 無資料庫、每 30 分鐘自動更新的繁體中文 AI 情報網站與四語 Podcast。
> 🌐 [線上網站](https://aidailycast.com/)

- 預設抓核心 12 個來源，`--all-sources` 啟用 33 個免費來源，包括台、日、韓媒體。已設定 X 或 Grok IMAP 時才額外採集。來源名單及 CLI 數字由 [sources/registry.py](sources/registry.py) 提供。
- 快訊只對新增 URL 做摘要。單一來源失敗時採用其餘可用來源，全部失敗則保留上次成功時間及快訊條目。每日台灣時間 07:00 開始嘗試出刊。
- `core/` 負責時區、去重、事件合併、關鍵字、來源上限與預算。摘要器只負責語言任務。靜態前端提供搜尋、分類、關鍵字追蹤及收藏。

## 本機開發與離線展示

使用 CPython 3.12.16 建立環境。正式排程、CI 和本機使用同一份套件鎖檔。

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -r requirements-dev.lock
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check cli core llm site_builder sources store
.venv/bin/python -m mypy core
```

用已收錄的日報建站即可展示首頁、快訊與訂閱源。建站只讀本機資料，不需 API 或模型金鑰。

```bash
.venv/bin/python -m site_builder.build --with-feeds --site-url http://localhost:8000/
.venv/bin/python -m http.server 8000 --bind 127.0.0.1 --directory public
```

以瀏覽器開啟 `http://localhost:8000/`。也可用 `--output-dir tests/fixtures/site` 搭配 `--public-dir /tmp/ai-digest-demo`，用小型測試資料展示。摘要、合成音訊與發布流程的離線驗收由下列測試提供。直接執行採集 CLI 即使指定 `--summarizer fake`，仍會存取資料來源。

```bash
.venv/bin/python -m pytest -q tests/test_digest_quality.py tests/test_podcast_releases.py tests/test_r5_impl_round5.py
```

品質評測用人工審閱的凍結輸入與模擬輸出，檢查摘要必要事實、素材指令干擾、同一事件合併及四語腳本。更換模型時，可把已審核的回應帶入這組 fixture 跑相同標準。

## 正式排程與交接

| 項目 | 設定與驗證 |
| --- | --- |
| 執行位置 | `.github/workflows/auto-update.yml` 以每小時 UTC :13、:43 和台灣時間 07:07 執行。它從最新 `main` 開始，通過測試後更新資料。 |
| 模型與音訊 | `GEMINI_API_KEY` 為 GitHub Secret，`GEMINI_MODEL` 為選用 Repository Variable。未設定金鑰時只重建既有網站。Podcast 優先使用 Gemini TTS，備援 edge-tts，執行環境要有 `ffmpeg`。 |
| 選用來源 | X 使用 Secrets `X_BEARER_TOKEN`、`X_LIST_ID`，以 `X_MONTHLY_BUDGET_USD`、`X_PRICE_PER_POST_USD` 控制選用的付費來源支出。Grok 使用 `IMAP_HOST`、`IMAP_USER`、`IMAP_PASSWORD`，寄件人篩選可設 `GROK_SENDER_FILTER`。 |
| 發布 | 工作流程使用 GitHub 提供的 token 上傳 Podcast Release、將 `output/` 寫回 `main`，並部署靜態網站至 `gh-pages`。Pages 來源為 `gh-pages` 的根目錄。若設 `BSKY_HANDLE`、`BSKY_APP_PASSWORD`，發布流程也會在 Bluesky 推播。 |
| Gemini 摘要觀測 | 以日誌事件 `gemini_request` 查看重試、延遲與 Token，以 `analysis_quality` 查看缺列、重複與降級比例。累積呼叫達 90 秒會告警。選填 `GEMINI_PRICED_MODEL`、每百萬 Token 的 `GEMINI_INPUT_USD_PER_MILLION` 與 `GEMINI_OUTPUT_USD_PER_MILLION`，可用 `GEMINI_REQUEST_WARN_USD` 設單次請求告警。費用是估計值，未提供對應價格時輸出空值。 |
| 健康檢查 | 台灣時間 08:00 後的符合條件排程檢查四語 Podcast、當日日報與網站。快訊以 `feed.json` 的 `_ai_daily.updated_at` 為最近成功時間，超過 90 分鐘或最近嘗試 0 個來源成功會告警。比對 `attempted_at`、`successful_sources` 與來源狀態以追查。 |
| 故障處理 | `refresh_status=degraded` 時查當次排程步驟，網站仍可用上一份快訊重建。損壞或寫入中斷的日報會略過，當日後續排程再嘗試。測試失敗時，排程按候選版本自身的依賴安裝、測試並採用通過版本。 |
| 手動操作 | `force_podcast` 控制重新產生，`podcast_langs` 接受 `zh-TW,ja,ko,en` 中的語言。正式環境的 `test_alert` 會略過更新並發出測試告警。 |

日報寫入先暫存 Markdown 與 JSON，再用原子替換更新兩個檔案。更新期間用中斷記號標明尚未完成的版本，排程與建站都略過該期，直到兩個檔案更新完成。快訊使用單檔原子替換。

詳細架構及工程權衡請見 [docs/作品集架構說明.md](docs/作品集架構說明.md)。
