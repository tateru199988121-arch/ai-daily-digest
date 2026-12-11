"""免費 Bluesky（AT Protocol）每日自動推播發文 CLI（零額外套件，使用既有 httpx）。

安全原則：
- 僅在環境變數同時設定 BSKY_HANDLE 與 BSKY_APP_PASSWORD 時才會發文；未設定時靜默略過並回傳 0。
- 透過 output/social/posted.json 記錄已發文的日期與語系，每天每語系最多發 1 則，避免每 30 分鐘重複洗版。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any

import httpx

BSKY_API = "https://bsky.social/xrpc"
DEFAULT_POSTED_LEDGER = Path("output/social/posted.json")
URL_PATTERN = re.compile(r"https?://[^\s]+")


def build_url_facets(text: str) -> list[dict[str, Any]]:
    """將文字中的 https:// 連結轉為 AT Protocol 的 UTF-8 byte-offset facets，讓 Bluesky 卡片可點擊。"""
    facets: list[dict[str, Any]] = []
    for match in URL_PATTERN.finditer(text):
        url = match.group(0).rstrip(".,);")
        start_char = match.start()
        end_char = start_char + len(url)
        byte_start = len(text[:start_char].encode("utf-8"))
        byte_end = len(text[:end_char].encode("utf-8"))
        facets.append(
            {
                "index": {"byteStart": byte_start, "byteEnd": byte_end},
                "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}],
            }
        )
    return facets


def load_posted_ledger(path: Path) -> dict[str, list[str]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(k): [str(x) for x in v]
        for k, v in raw.items()
        if isinstance(v, list)
    }


def save_posted_ledger(path: Path, ledger: dict[str, list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 只保留最近 30 天紀錄
    trimmed = dict(sorted(ledger.items(), reverse=True)[:30])
    path.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def post_to_bluesky(
    handle: str,
    app_password: str,
    posts: list[tuple[str, str]],
    *,
    http_post=None,
) -> list[str]:
    """登入 Bluesky 並發布 [(lang, text), ...]；回傳成功發文的語系清單。"""
    if not posts:
        return []
    sender = http_post or (
        lambda url, headers, body: httpx.post(url, headers=headers, json=body, timeout=20.0)
    )
    sess_resp = sender(
        f"{BSKY_API}/com.atproto.server.createSession",
        {"Content-Type": "application/json"},
        {"identifier": handle, "password": app_password},
    )
    sess_resp.raise_for_status()
    session = sess_resp.json()
    access_jwt = session["accessJwt"]
    did = session["did"]

    posted_langs: list[str] = []
    for lang, text in posts:
        trimmed = text.strip()[:300]
        record: dict[str, Any] = {
            "$type": "app.bsky.feed.post",
            "text": trimmed,
            "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        facets = build_url_facets(trimmed)
        if facets:
            record["facets"] = facets
        resp = sender(
            f"{BSKY_API}/com.atproto.repo.createRecord",
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {access_jwt}",
            },
            {"repo": did, "collection": "app.bsky.feed.post", "record": record},
        )
        resp.raise_for_status()
        posted_langs.append(lang)
    return posted_langs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="每日自動發送 4 國 Podcast 推播貼文至 Bluesky（選配）")
    parser.add_argument("--social-json", type=Path, default=Path("public/social.json"))
    parser.add_argument("--ledger", type=Path, default=DEFAULT_POSTED_LEDGER)
    parser.add_argument("--langs", default="zh-TW,ja,ko,en")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if not args.social_json.is_file():
        print("找不到 social.json，略過社群推播。")
        return 0

    data = json.loads(args.social_json.read_text(encoding="utf-8"))
    issue_date = str(data.get("date") or "").strip()
    languages = data.get("languages") if isinstance(data.get("languages"), dict) else {}
    if not issue_date or not languages:
        return 0

    ledger = load_posted_ledger(args.ledger)
    already = set(ledger.get(issue_date, []))
    target_langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    pending: list[tuple[str, str]] = []
    for lang in target_langs:
        if lang in already:
            continue
        entry = languages.get(lang)
        if isinstance(entry, dict) and entry.get("short_post"):
            pending.append((lang, str(entry["short_post"])))

    if not pending:
        print(f"日期 {issue_date} 的目標語系皆已推播完成，略過。")
        return 0

    if args.dry_run:
        for lang, text in pending:
            print(f"[DRY-RUN {lang}]\n{text}\n")
        return 0

    handle = os.environ.get("BSKY_HANDLE", "").strip()
    app_password = os.environ.get("BSKY_APP_PASSWORD", "").strip()
    if not handle or not app_password:
        print("ℹ️ 未設定 BSKY_HANDLE / BSKY_APP_PASSWORD，略過 Bluesky 自動推播。")
        return 0

    try:
        posted = post_to_bluesky(handle, app_password, pending)
    except Exception as exc:
        print(f"⚠️ Bluesky 自動推播失敗（不影響網站部署）：{type(exc).__name__}: {exc}")
        return 0

    if posted:
        ledger[issue_date] = sorted(already | set(posted))
        save_posted_ledger(args.ledger, ledger)
        print(f"✅ 已完成 Bluesky 推播（{issue_date}）：{', '.join(posted)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
