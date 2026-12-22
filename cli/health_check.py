"""每日節目與日報健康檢查 CLI（僅使用標準庫與 core.health）。"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.request

from core.health import (
    PODCAST_FEEDS,
    TAIPEI_TZ,
    HeadResult,
    check_daily_json,
    check_feed_health,
    check_html_scores,
    check_podcast_episode,
    check_script_language,
    check_update_job,
    format_report,
    matches_episode_url,
    parse_latest_episode,
    should_check,
)

DEFAULT_BASE_URL = "https://aidailycast.com"
DEFAULT_TIMEOUT = 20
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_RETRY_DELAY = 20.0

Fetcher = Callable[[str, str], tuple[int, dict[str, str], str]]


def default_http_fetch(url: str, method: str = "GET") -> tuple[int, dict[str, str], str]:
    """使用標準庫 urllib.request 發送 GET/HEAD 請求。"""
    headers = {"User-Agent": "ai-daily-health-check/1.0"}
    if method == "RANGE":
        headers["Range"] = "bytes=0-0"
    req = urllib.request.Request(url, method="GET" if method == "RANGE" else method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
            status = getattr(resp, "status", resp.getcode())
            headers = {k.lower(): v for k, v in resp.headers.items()}
            body = "" if method != "GET" else resp.read().decode("utf-8", errors="replace")
            return int(status), headers, body
    except urllib.error.HTTPError as exc:
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return int(exc.code), headers, ""


def fetch_with_retry(
    url: str,
    *,
    method: str = "GET",
    fetcher: Fetcher = default_http_fetch,
    sleep_fn: Callable[[float], Any] = time.sleep,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    retry_delay: float = DEFAULT_RETRY_DELAY,
) -> tuple[int | None, dict[str, str], str, str | None]:
    """發送 HTTP 請求；網路錯誤或非 200 時最多嘗試 3 次、間隔 20 秒。"""
    last_status: int | None = None
    last_headers: dict[str, str] = {}
    last_body = ""
    last_error: str | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            status, headers, body = fetcher(url, method)
            norm_headers = {k.lower(): v for k, v in headers.items()}
            if status == 200 or (method == "RANGE" and status == 206):
                return status, norm_headers, body, None
            last_status = status
            last_headers = norm_headers
            last_body = body
            last_error = f"HTTP {status}"
        except Exception as exc:  # noqa: BLE001
            last_status = None
            last_headers = {}
            last_body = ""
            last_error = str(exc) or exc.__class__.__name__

        if attempt < max_attempts:
            sleep_fn(retry_delay)

    return last_status, last_headers, last_body, last_error


def _parse_content_length(headers: dict[str, str]) -> int | None:
    raw = headers.get("content-length")
    if raw is None:
        return None
    raw_str = str(raw).strip()
    return int(raw_str) if raw_str.isdigit() else None


def probe_audio(url: str, fetcher: Fetcher, sleep_fn: Callable[[float], Any]) -> HeadResult:
    status, headers, _, error = fetch_with_retry(
        url, method="HEAD", fetcher=fetcher, sleep_fn=sleep_fn
    )
    size = _parse_content_length(headers)
    if status in (403, 405, 501) or (status == 200 and size is None):
        status, headers, _, error = fetch_with_retry(
            url, method="RANGE", fetcher=fetcher, sleep_fn=sleep_fn
        )
        if status == 206:
            # 部分回應的 Content-Length 只有一個位元組。
            total = headers.get("content-range", "").partition("/")[2]
            size = int(total) if total.isdigit() else None
            status = 200
        else:
            size = _parse_content_length(headers)
    return HeadResult(status=status, content_length=size, error=error if status is None else None)


def run_health_check(
    *,
    now: datetime | None = None,
    event_name: str = "workflow_dispatch",
    output_dir: Path = Path("output"),
    base_url: str = DEFAULT_BASE_URL,
    update_result: str | None = None,
    code_status: str | None = None,
    good_commit: str | None = None,
    fetcher: Fetcher = default_http_fetch,
    sleep_fn: Callable[[float], Any] = time.sleep,
    wait_seconds: float = 0.0,
    force: bool = False,
    check_feed: bool = False,
    refresh_status: str | None = None,
) -> tuple[int, str, list[str]]:
    """執行完整健康檢查並回傳 (exit_code, summary_text, error_annotations)。"""
    current = now if now is not None else datetime.now(timezone.utc)
    tw_now = (
        current.astimezone(TAIPEI_TZ)
        if current.tzinfo is not None
        else current.replace(tzinfo=TAIPEI_TZ)
    )

    if not force and not should_check(tw_now, event_name):
        return 0, "", []

    if wait_seconds > 0:
        sleep_fn(wait_seconds)

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write("checked=true\n")

    today_date = tw_now.date()
    today_str = today_date.isoformat()
    root_url = base_url.rstrip("/")

    issues: list[str] = []
    durations: dict[str, int] = {}

    # 1. 更新 job 狀態與回退檢查
    issues.extend(check_update_job(update_result, code_status, good_commit))

    if refresh_status == "degraded":
        issues.append("自動更新有降級步驟，請檢查當次排程紀錄")

    if check_feed:
        status, _, body, error = fetch_with_retry(
            f"{root_url}/feed.json", method="GET", fetcher=fetcher, sleep_fn=sleep_fn
        )
        if error is not None or status != 200:
            issues.append(f"公開快訊 feed 無法取得（{error or status}）")
        else:
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            metadata = data.get("_ai_daily") if isinstance(data, dict) else None
            issues.extend(check_feed_health(metadata, tw_now))

    # 2. Podcast 腳本、feed 與音檔檢查
    for spec in PODCAST_FEEDS:
        if spec.lang != "zh-TW":
            script_path = output_dir / "podcast" / f"{today_str}{spec.audio_suffix}.json"
            try:
                metadata = json.loads(script_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                metadata = None
            script = metadata.get("script") if isinstance(metadata, dict) else None
            if isinstance(script, str):
                script_issue = check_script_language(spec.lang, script)
                if script_issue:
                    issues.append(script_issue)

        feed_url = f"{root_url}/{spec.feed_path}"
        status, _, body, error = fetch_with_retry(
            feed_url, method="GET", fetcher=fetcher, sleep_fn=sleep_fn
        )
        if error is not None or status != 200:
            issues.append(f"{spec.label} Podcast feed 無法取得（{feed_url}：{error or status}）")
            continue

        try:
            episode = parse_latest_episode(body)
        except Exception as exc:  # noqa: BLE001
            issues.append(f"{spec.label} Podcast feed XML 解析失敗（{exc}）")
            continue

        if episode is None:
            issues.extend(check_podcast_episode(spec.lang, None, today_str))
            continue

        # 若最新一集不是今天，不需再抓音檔 HEAD，直接交給純函式報 1 個問題
        if not matches_episode_url(episode.audio_url, today_str, spec.audio_suffix):
            issues.extend(check_podcast_episode(spec.lang, episode, today_str))
            continue

        durations[spec.lang] = episode.duration_sec
        head_result = probe_audio(episode.audio_url, fetcher, sleep_fn)
        issues.extend(check_podcast_episode(spec.lang, episode, today_str, head_result))

    # 3. 本機 checkout 的日報 JSON 檢查
    daily_json_path = output_dir / f"{today_str}.json"
    daily_data: dict[str, Any] | None = None
    if daily_json_path.is_file():
        try:
            loaded = json.loads(daily_json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                daily_data = loaded
        except (OSError, ValueError):
            daily_data = None
    issues.extend(check_daily_json(daily_data, today_str))

    # 4. 今日日報 HTML 與首頁檢查
    daily_html_url = f"{root_url}/daily/{today_str}.html"
    d_status, _, d_body, d_error = fetch_with_retry(
        daily_html_url, method="GET", fetcher=fetcher, sleep_fn=sleep_fn
    )
    if d_error is not None or d_status != 200:
        issues.append(f"今日日報頁面無法開啟（{daily_html_url}：{d_error or d_status}）")
    else:
        issues.extend(check_html_scores(d_body, "日報頁"))

    home_url = f"{root_url}/"
    home_status, _, home_body, home_error = fetch_with_retry(
        home_url, method="GET", fetcher=fetcher, sleep_fn=sleep_fn
    )
    if home_error is not None or home_status != 200:
        issues.append(f"網站首頁無法開啟（{home_url}：{home_error or home_status}）")
    else:
        issues.extend(check_html_scores(home_body, "首頁"))

    summary, annotations = format_report(today_date, issues, durations)
    exit_code = 1 if issues else 0
    return exit_code, summary, annotations


def _write_step_summary(summary_text: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_path or not summary_text:
        return
    with open(summary_path, "a", encoding="utf-8") as fh:
        fh.write(summary_text + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="每日 Podcast 與日報健康檢查")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--wait-seconds", type=float, default=0.0)
    parser.add_argument("--event-name", default=os.environ.get("GITHUB_EVENT_NAME", "workflow_dispatch"))
    parser.add_argument("--update-result", default=os.environ.get("UPDATE_RESULT", ""))
    parser.add_argument("--code-status", default=os.environ.get("CODE_STATUS", ""))
    parser.add_argument("--good-commit", default=os.environ.get("GOOD_COMMIT", ""))
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--check-feed", action="store_true", help="檢查公開快訊的同步狀態")
    parser.add_argument("--refresh-status", default=os.environ.get("REFRESH_STATUS", ""))
    args = parser.parse_args(argv)

    exit_code, summary, annotations = run_health_check(
        event_name=args.event_name,
        output_dir=Path(args.output_dir),
        base_url=args.base_url,
        update_result=args.update_result or None,
        code_status=args.code_status or None,
        good_commit=args.good_commit or None,
        wait_seconds=args.wait_seconds,
        force=args.force,
        check_feed=args.check_feed,
        refresh_status=args.refresh_status or None,
    )

    if summary:
        print(summary)
        _write_step_summary(summary)
    for ann in annotations:
        print(ann)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
