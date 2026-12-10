"""每日通勤 AI Podcast 自動生成器：日報 JSON → 台灣口語播報稿 → edge-tts 合成 MP3。"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Callable
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any
from zoneinfo import ZoneInfo

import httpx

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"
DEFAULT_RATE = "+0%"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


def _select_top_entries(issue: dict[str, Any]) -> list[dict[str, Any]]:
    entries = issue.get("entries") if isinstance(issue.get("entries"), list) else []
    top_urls = issue.get("top_urls") if isinstance(issue.get("top_urls"), list) else []
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for url in top_urls:
        for entry in entries:
            if str(entry.get("url") or "") == str(url) and str(url) not in seen:
                selected.append(entry)
                seen.add(str(url))
                break
        if len(selected) >= 3:
            break
    for entry in entries:
        u = str(entry.get("url") or "")
        if u not in seen:
            selected.append(entry)
            seen.add(u)
        if len(selected) >= 3:
            break
    return selected[:3]


def clean_script_for_tts(raw_text: str) -> str:
    """清掉 Markdown 符號、網址與舞台指示括號，確保語音朗讀自然流暢。"""
    text = re.sub(r"https?://\S+", "", raw_text or "")
    text = re.sub(r"[#*`_~]+", "", text)
    text = re.sub(r"\[[^\]]*\]", "", text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n\n".join(lines).strip()


def build_template_script(issue: dict[str, Any]) -> str:
    """確定性保底口語稿：無需 LLM 也能產生自然流暢的台灣口語通勤早報。"""
    issue_date = str(issue.get("date") or "今天")
    entries = issue.get("entries") if isinstance(issue.get("entries"), list) else []
    top = _select_top_entries(issue)
    keywords = issue.get("keywords") if isinstance(issue.get("keywords"), list) else []
    learn = issue.get("learn") if isinstance(issue.get("learn"), dict) else None

    paragraphs: list[str] = [
        f"早安，歡迎收聽 {issue_date} 的 AI 每日日報通勤早報。今天我們從全球最新消息裡，幫你精選了 {len(entries)} 則重點，花三分鐘帶你快速掌握今天最關鍵的三件事。"
    ]

    transitions = ["先來看今天的第一個焦點。", "接著看第二個重點。", "第三個值得留意的消息是，"]
    for idx, entry in enumerate(top):
        title = str(entry.get("title") or "").strip()
        summary = str(entry.get("summary") or "").strip()
        prefix = transitions[idx] if idx < len(transitions) else "另外，"
        paragraphs.append(f"{prefix}{title}。{summary}")

    if keywords:
        kw_text = "、".join(str(k) for k in keywords[:5])
        paragraphs.append(f"除了這幾個焦點之外，今天討論度明顯上升的關鍵字包含 {kw_text}，有興趣的話通勤途中可以多留意相關動態。")

    if learn:
        l_title = str(learn.get("title") or "").strip()
        l_summary = str(learn.get("summary") or "").strip()
        paragraphs.append(f"最後，今天可以學什麼呢？推薦你可以看看「{l_title}」。{l_summary}")

    paragraphs.append("以上就是今天的 AI 每日日報通勤快報，所有新聞的完整原文連結都已經整理在網站上。祝你今天工作與學習順心，我們明天早上見！")
    return "\n\n".join(paragraphs)


def _prompt_payload(issue: dict[str, Any]) -> str:
    template = (
        Path(__file__).resolve().parent.parent / "prompts" / "podcast.md"
    ).read_text(encoding="utf-8")
    top = _select_top_entries(issue)
    slim = {
        "date": issue.get("date"),
        "total_entries": len(issue.get("entries") or []),
        "top_highlights": [
            {
                "title": e.get("title"),
                "summary": e.get("summary"),
                "category": e.get("category"),
                "source": e.get("source"),
                "score": e.get("score"),
            }
            for e in top
        ],
        "rising_keywords": (issue.get("keywords") or [])[:6],
        "learn": issue.get("learn"),
    }
    return template + "\n\n今日日報資料：\n" + json.dumps(slim, ensure_ascii=False, indent=2)


def _script_via_gemini(prompt: str) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("缺少 GEMINI_API_KEY")
    model = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    url = GEMINI_ENDPOINT.format(model=model)
    resp = httpx.post(
        url,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.65},
        },
        timeout=90.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    parts = payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    cleaned = clean_script_for_tts(text)
    if len(cleaned) < 120:
        raise RuntimeError("Gemini 產出的播報腳本過短")
    return cleaned


def _script_via_agy(prompt: str) -> str:
    result = subprocess.run(
        [
            "agy",
            "-p",
            prompt,
            "--sandbox",
            "--model",
            "gemini-4-neon-low",
            "--output-format",
            "json",
            "--print-timeout",
            "5m",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=5 * 60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"agy 結束碼 {result.returncode}")
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict) or payload.get("status") != "SUCCESS":
        raise RuntimeError("agy 狀態非 SUCCESS")
    cleaned = clean_script_for_tts(str(payload.get("response") or ""))
    if len(cleaned) < 120:
        raise RuntimeError("agy 產出的播報腳本過短")
    return cleaned


def generate_script(issue: dict[str, Any], backend: str = "gemini") -> tuple[str, str]:
    """依指定後端產出播報腳本；LLM 失敗時自動降級至保底口語模板，回傳 (script, used_backend)。"""
    if backend == "template":
        return build_template_script(issue), "template"
    prompt = _prompt_payload(issue)
    try:
        if backend == "gemini":
            return _script_via_gemini(prompt), "gemini"
        if backend == "agy":
            return _script_via_agy(prompt), "agy"
    except Exception as exc:
        print(f"警告：{backend} Podcast 腳本生成失敗，改用保底口語模板（{type(exc).__name__}: {exc}）")
    return build_template_script(issue), "template"


def _split_tts_chunks(text: str, max_chars: int = 220) -> list[str]:
    """依段落與句號切分為短段，避免單次 WebSocket 過長被斷線。"""
    chunks: list[str] = []
    for para in text.split("\n\n"):
        cleaned = para.strip()
        if not cleaned:
            continue
        if len(cleaned) <= max_chars:
            chunks.append(cleaned)
            continue
        buf = ""
        for sentence in re.split(r"(?<=[。！？!?])", cleaned):
            if not sentence:
                continue
            if buf and len(buf) + len(sentence) > max_chars:
                chunks.append(buf.strip())
                buf = sentence
            else:
                buf += sentence
        if buf.strip():
            chunks.append(buf.strip())
    return chunks


async def _synthesize_edge_tts(text: str, out_mp3: Path, voice: str, rate: str) -> None:
    import edge_tts

    chunks = _split_tts_chunks(text)
    audio_bytes = bytearray()
    for chunk in chunks:
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                kwargs = {"rate": rate} if rate and rate != "+0%" else {}
                communicate = edge_tts.Communicate(text=chunk, voice=voice, **kwargs)
                part = bytearray()
                async for msg in communicate.stream():
                    if msg.get("type") == "audio":
                        part.extend(msg["data"])
                if not part:
                    raise RuntimeError("edge-tts 未回傳音訊資料")
                audio_bytes.extend(part)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                await asyncio.sleep(1.5 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
    out_mp3.write_bytes(bytes(audio_bytes))


def default_tts_synth(text: str, out_mp3: Path, voice: str, rate: str) -> None:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp3 = out_mp3.with_suffix(".mp3.tmp")
    try:
        asyncio.run(_synthesize_edge_tts(text, tmp_mp3, voice, rate))
        os.replace(tmp_mp3, out_mp3)
    except Exception:
        if tmp_mp3.exists():
            tmp_mp3.unlink()
        raise


def prune_old_podcasts(podcast_dir: Path, keep_latest: int = 7) -> list[str]:
    """只保留最新 keep_latest 期 MP3 與對應 metadata，避免 Git Repo 空間膨脹。"""
    if not podcast_dir.exists() or keep_latest <= 0:
        return []
    mp3s = sorted(podcast_dir.glob("*.mp3"), reverse=True)
    removed: list[str] = []
    for stale in mp3s[keep_latest:]:
        stale.unlink(missing_ok=True)
        removed.append(stale.name)
        meta = stale.with_suffix(".json")
        if meta.exists():
            meta.unlink(missing_ok=True)
            removed.append(meta.name)
    return removed


def generate_podcast_for_issue(
    issue_json_path: Path,
    podcast_dir: Path,
    *,
    backend: str = "gemini",
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    force: bool = False,
    keep_latest: int = 7,
    script_fn: Callable[[dict[str, Any], str], tuple[str, str]] = generate_script,
    tts_fn: Callable[[str, Path, str, str], None] = default_tts_synth,
) -> Path:
    """為單期日報 JSON 產出 MP3 與 metadata JSON，回傳 MP3 路徑。"""
    issue = json.loads(issue_json_path.read_text(encoding="utf-8"))
    issue_date = str(issue.get("date") or issue_json_path.stem).strip()
    podcast_dir.mkdir(parents=True, exist_ok=True)

    mp3_path = podcast_dir / f"{issue_date}.mp3"
    meta_path = podcast_dir / f"{issue_date}.json"
    if mp3_path.is_file() and meta_path.is_file() and not force:
        return mp3_path

    script, used_backend = script_fn(issue, backend)
    tts_fn(script, mp3_path, voice, rate)

    char_count = len(re.sub(r"\s+", "", script))
    est_seconds = max(30, int(char_count / 4.6))
    size_bytes = mp3_path.stat().st_size if mp3_path.is_file() else 0
    meta = {
        "date": issue_date,
        "title": f"AI 每日日報通勤早報 {issue_date}",
        "voice": voice,
        "rate": rate,
        "backend": used_backend,
        "char_count": char_count,
        "duration_sec": est_seconds,
        "bytes": size_bytes,
        "generated_at": datetime.now(TAIPEI_TZ).isoformat(),
        "script": script,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    prune_old_podcasts(podcast_dir, keep_latest=keep_latest)
    return mp3_path


def _find_latest_issue_json(output_dir: Path) -> Path | None:
    candidates = sorted(
        [p for p in output_dir.glob("*.json") if p.name != "feed.json"],
        reverse=True,
    )
    return candidates[0] if candidates else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="產出每日台灣腔 AI 通勤 Podcast MP3")
    parser.add_argument("--date", default=None, help="指定日報日期 YYYY-MM-DD（預設最新一期）")
    parser.add_argument("--output-dir", default="output", help="日報 JSON 目錄")
    parser.add_argument(
        "--backend",
        choices=("gemini", "agy", "template"),
        default="gemini",
        help="口語腳本生成後端（失敗自動降級為 template）",
    )
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="edge-tts 語音角色")
    parser.add_argument("--rate", default=DEFAULT_RATE, help="語速（例如 +6%%）")
    parser.add_argument("--force", action="store_true", help="即使當天 MP3 已存在也重新生成")
    parser.add_argument("--keep-latest", type=int, default=7, help="保留最新幾期 MP3")
    args = parser.parse_args(argv)

    out_dir = Path(args.output_dir)
    if args.date:
        issue_path = out_dir / f"{args.date}.json"
    else:
        issue_path = _find_latest_issue_json(out_dir)

    if issue_path is None or not issue_path.is_file():
        print("找不到可生成 Podcast 的日報 JSON。")
        return 1

    mp3 = generate_podcast_for_issue(
        issue_path,
        out_dir / "podcast",
        backend=args.backend,
        voice=args.voice,
        rate=args.rate,
        force=args.force,
        keep_latest=args.keep_latest,
    )
    print(mp3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
