---
name: podcast-ops
description: 確認 AI 每日日報當天有沒有真的出刊、補出缺的一集、調整「旗艦模型保底頭條」規則。沒出刊、run 是綠燈但沒新節目、選稿漏掉重大模型發表時使用。不要用來改節目名稱、封面、介紹或信箱。
---

# Podcast 出刊檢查與補出

## 出刊沒有：看產出，不看 run 顏色

下面的日期換成當天（台灣時間）。

```bash
gh release view podcast-2026-12-24 --json assets -q '.assets[].name'   # 要有四個 mp3
D=$(mktemp -d); gh release download podcast-2026-12-24 -D "$D"
for f in "$D"/*.mp3; do echo "$f"; ffprobe -v error -show_entries format=duration -of csv=p=0 "$f"; ffmpeg -v error -i "$f" -f null -; done
curl -s -o /dev/null -w "%{http_code}\n" https://aidailycast.com/daily/2026-12-24.html
curl -s https://aidailycast.com/social.json | grep -m1 '"date"'
for f in podcast podcast-ja podcast-ko podcast-en; do echo "$f"; curl -s https://aidailycast.com/$f.xml | grep -o '<pubDate>[^<]*' | head -3; done
gh run view <run-id> --log | grep -E 'ModuleNotFoundError|日報產出失敗|##\[error|執行環境'
```

「每日節目檢查」一天只跑一次，快取命中會直接跳過，它的綠燈不算證據。

## 補出

1. 先 `gh run list --workflow auto-update.yml --limit 3`，確認沒有 run 在進行。
2. 外部排程在整點與半點觸發，避開 :58–:06、:28–:36。
3. `gh workflow run auto-update.yml --ref main`。四語生成約 15–20 分鐘。
4. 不要開 `force_podcast`：當天日報沒產出時，會重做前一天那集。
5. 有 run 在進行時不要合併到 main：workflow 直接 push，不 rebase，會推送失敗。

## 旗艦模型保底頭條（`cli/podcast.py`）

- 保底條件：score>=8、同一子句有發表動詞、模型不是比較對象或被搭載；實驗室名寫在模型名之前，模型名是子句開頭時寫在哪都算。
- 同一模型只留一則，最多保底 3 個；前兩天同語言播過（`output/podcast/*.json` 的 `picked_urls`）就不保底。
- 新增實驗室或模型家族：改 `_FLAGSHIP_MODELS` 與 `_FLAGSHIP_FAMILIES`（順序要一致），測試寫在 `tests/test_flagship_headline.py`。
- 沒列入：Gemini Helium 這類代號、Meta Muse（要不要算由老闆決定）。發表動詞和模型名被逗號分在不同子句時也不會保底。
- 驗證：`python -m pytest tests/test_flagship_headline.py tests/test_cross_day_dedup.py -q`

## 踩過的坑

- 測試不能寫到 runner 檔案（`GITHUB_PATH` 等）。12/24 因此換掉正式步驟的 python。
- 不要在 pytest 裡比對 `docs/auto-update.workflow.yml` 和 workflow：回退時 `docs/` 是舊版，好版本會全被判壞。比對放在 `code-check.yml`。
- workflow 裡新增可略過的步驟，要經 `.github/scripts/run_cli.py` 執行。
- 相關紀錄：`docs/糾正紀錄.md`。
