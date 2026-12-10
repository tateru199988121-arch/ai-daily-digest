"""每日通勤 AI Podcast 自動生成器：動態選題 → 雙人台灣口語腳本 → Gemini 原生真人感雙人 TTS（自動備援雙聲線 edge-tts）。"""

from __future__ import annotations

import argparse
import asyncio
import base64
from collections.abc import Callable
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
import wave
from zoneinfo import ZoneInfo

import httpx

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

# 雙人主持人設定
SPEAKER_A = "小晴"
SPEAKER_B = "阿凱"

# Gemini 原生多講者 TTS（NotebookLM 同級真人感）
DEFAULT_GEMINI_SCRIPT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_TTS_MODELS = (
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
)
GEMINI_VOICE_A = "Aoede"   # 親切自然女聲
GEMINI_VOICE_B = "Puck"    # 輕鬆俐落男聲

# edge-tts 台灣雙聲線自動備援
EDGE_VOICE_A = "zh-TW-HsiaoChenNeural"
EDGE_VOICE_B = "zh-TW-YunJheNeural"

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


def select_podcast_entries(issue: dict[str, Any]) -> list[dict[str, Any]]:
    """動態挑選今日值得播報的重要新聞：大新聞日最多 9 則，清淡日精簡不灌水。"""
    raw_entries = issue.get("entries") if isinstance(issue.get("entries"), list) else []
    entries = [e for e in raw_entries if isinstance(e, dict)]
    if not entries:
        return []

    def _score(entry: dict[str, Any]) -> int:
        val = entry.get("score")
        if isinstance(val, bool):
            return 0
        if isinstance(val, (int, float)):
            return int(val)
        try:
            return int(str(val).strip())
        except ValueError:
            return 0

    ranked = sorted(entries, key=lambda e: (_score(e), str(e.get("published_at") or "")), reverse=True)

    high = [e for e in ranked if _score(e) >= 8]
    if len(high) >= 4:
        return high[:9]

    mid = [e for e in ranked if _score(e) >= 7]
    if len(mid) >= 3:
        return mid[:6]

    return ranked[: min(3, len(ranked))]


def target_char_range(item_count: int) -> tuple[int, int]:
    """依當日重要新聞則數動態決定播報字數，有大事多聊、沒大事精簡。"""
    if item_count <= 3:
        return 750, 1050
    if item_count <= 6:
        return 1350, 1800
    return 1900, 2500


def clean_script_for_tts(raw_text: str) -> str:
    """清掉 Markdown、網址與舞台指示，並標準化雙人講者前綴。"""
    text = re.sub(r"https?://\S+", "", raw_text or "")
    text = re.sub(r"[#*`_~]+", "", text)
    text = re.sub(r"[\(（\[][^\)）\]]{0,24}[\)）\]]", "", text)
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(rf"^{SPEAKER_A}\s*[:：]\s*", f"{SPEAKER_A}：", line)
        line = re.sub(rf"^{SPEAKER_B}\s*[:：]\s*", f"{SPEAKER_B}：", line)
        lines.append(line)
    return "\n".join(lines).strip()


def parse_dialogue_turns(script: str) -> list[tuple[str, str]]:
    """將腳本解析為 [(speaker, text), ...] 對話輪次。"""
    turns: list[tuple[str, str]] = []
    current_speaker = SPEAKER_A
    for raw_line in script.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(f"{SPEAKER_A}："):
            current_speaker = SPEAKER_A
            body = line[len(f"{SPEAKER_A}：") :].strip()
        elif line.startswith(f"{SPEAKER_B}："):
            current_speaker = SPEAKER_B
            body = line[len(f"{SPEAKER_B}：") :].strip()
        else:
            body = line
        if not body:
            continue
        if turns and turns[-1][0] == current_speaker and len(turns[-1][1]) + len(body) < 220:
            turns[-1] = (current_speaker, turns[-1][1] + " " + body)
        else:
            turns.append((current_speaker, body))
    return turns


def build_template_script(issue: dict[str, Any]) -> str:
    """確定性保底雙人對話腳本：無需 LLM 也能產生自然流暢的動態長度早報。"""
    issue_date = str(issue.get("date") or "今天")
    picked = select_podcast_entries(issue)
    keywords = issue.get("keywords") if isinstance(issue.get("keywords"), list) else []
    learn = issue.get("learn") if isinstance(issue.get("learn"), dict) else None

    lines: list[str] = [
        f"{SPEAKER_A}：哈囉大家早安，歡迎收聽 {issue_date} 的 AI 每日日報通勤早報，我是小晴。",
        f"{SPEAKER_B}：早安，我是阿凱。今天總共幫大家挑出 {len(picked)} 則最關鍵的 AI 動態，份量滿紮實的，我們直接切重點來聊吧！",
    ]

    for idx, entry in enumerate(picked):
        title = str(entry.get("title") or "").strip()
        summary = str(entry.get("summary") or "").strip()
        category = str(entry.get("category") or "AI").strip()
        if idx % 2 == 0:
            lines.append(f"{SPEAKER_A}：先來看這則跟{category}有關的焦點，{title}。{summary}")
            lines.append(f"{SPEAKER_B}：沒錯，這件事其實滿值得持續追蹤，對接下來整個生態系的發展影響不小。")
        else:
            lines.append(f"{SPEAKER_B}：接著換我分享這則也很受矚目的消息，{title}。{summary}")
            lines.append(f"{SPEAKER_A}：對啊，現在 AI 演進的速度真的越來越快，每天通勤聽一下才不會脫節。")

    if keywords:
        kw_text = "、".join(str(k) for k in keywords[:5])
        lines.append(f"{SPEAKER_A}：另外今天討論度衝高最明顯的關鍵字包含 {kw_text}，大家可以在網站的即時快訊裡直接點標籤看細節。")

    if learn:
        l_title = str(learn.get("title") or "").strip()
        l_summary = str(learn.get("summary") or "").strip()
        lines.append(f"{SPEAKER_B}：最後聊一下今天可以學什麼，推薦大家可以去看看「{l_title}」。{l_summary}")

    lines.append(f"{SPEAKER_A}：以上就是今天的 AI 每日日報通勤對談，所有新聞的完整原文連結都在網站上。祝你通勤順利，我們明天早上見！")
    lines.append(f"{SPEAKER_B}：明天見，掰掰！")
    return "\n".join(lines)


def _prompt_payload(issue: dict[str, Any]) -> str:
    template = (
        Path(__file__).resolve().parent.parent / "prompts" / "podcast.md"
    ).read_text(encoding="utf-8")
    picked = select_podcast_entries(issue)
    min_chars, max_chars = target_char_range(len(picked))
    slim = {
        "date": issue.get("date"),
        "selected_count": len(picked),
        "target_chars": f"{min_chars}～{max_chars} 字",
        "highlights": [
            {
                "title": e.get("title"),
                "summary": e.get("summary"),
                "category": e.get("category"),
                "source": e.get("source"),
                "score": e.get("score"),
            }
            for e in picked
        ],
        "rising_keywords": (issue.get("keywords") or [])[:6],
        "learn": issue.get("learn"),
    }
    return template + "\n\n今日日報資料：\n" + json.dumps(slim, ensure_ascii=False, indent=2)


def _script_via_gemini(prompt: str) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("缺少 GEMINI_API_KEY")
    model = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_SCRIPT_MODEL).strip()
    url = GEMINI_ENDPOINT.format(model=model)
    resp = httpx.post(
        url,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.72},
        },
        timeout=120.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    parts = payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    cleaned = clean_script_for_tts(text)
    if len(cleaned) < 200:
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
    if len(cleaned) < 200:
        raise RuntimeError("agy 產出的播報腳本過短")
    return cleaned


def generate_script(issue: dict[str, Any], backend: str = "gemini") -> tuple[str, str]:
    """依指定後端產出雙人對談播報腳本；失敗時自動降級至保底口語模板。"""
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


def _group_turns_for_tts(
    turns: list[tuple[str, str]], max_chars: int = 900
) -> list[list[tuple[str, str]]]:
    groups: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    cur_len = 0
    for spk, text in turns:
        if current and cur_len + len(text) > max_chars:
            groups.append(current)
            current = []
            cur_len = 0
        current.append((spk, text))
        cur_len += len(text)
    if current:
        groups.append(current)
    return groups


def _pcm_to_mp3(pcm_bytes: bytes, out_mp3: Path, sample_rate: int = 24000) -> float:
    """將 Gemini 回傳的 24kHz 16-bit mono PCM 轉檔為 96kbps MP3 並回傳實際秒數。"""
    duration = len(pcm_bytes) / float(sample_rate * 2)
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("系統缺少 ffmpeg，無法將 Gemini PCM 轉為 MP3")

    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / "combined.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_bytes)
        tmp_mp3 = out_mp3.with_suffix(".mp3.tmp")
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(wav_path),
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-codec:a",
                "libmp3lame",
                "-b:a",
                "96k",
                str(tmp_mp3),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            tmp_mp3.unlink(missing_ok=True)
            raise RuntimeError(f"ffmpeg 轉檔失敗：{proc.stderr[-300:]}")
        os.replace(tmp_mp3, out_mp3)
    return duration


def _synthesize_gemini_tts(script: str, out_mp3: Path) -> tuple[str, float]:
    """透過 Gemini 原生多講者 TTS 合成高自然度雙人台灣口語 Podcast，回傳 (engine_label, duration_sec)。"""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("缺少 GEMINI_API_KEY，無法使用 Gemini 原生 TTS")

    turns = parse_dialogue_turns(script)
    if not turns:
        raise RuntimeError("腳本無有效對話輪次")
    groups = _group_turns_for_tts(turns, max_chars=850)

    preferred_model = os.environ.get("GEMINI_TTS_MODEL", "").strip()
    model_candidates = (
        (preferred_model,) + DEFAULT_GEMINI_TTS_MODELS
        if preferred_model
        else DEFAULT_GEMINI_TTS_MODELS
    )

    last_err = ""
    for model in model_candidates:
        url = GEMINI_ENDPOINT.format(model=model)
        pcm_all = bytearray()
        sample_rate = 24000
        ok = True
        for idx, grp in enumerate(groups):
            dialogue_text = "\n".join(f"{spk}: {txt}" for spk, txt in grp)
            prompt = (
                "請以自然親切、有情緒起伏與呼吸停頓的台灣國語 Podcast 雙人聊天語氣唸出以下對話，"
                "像兩位台灣科技朋友在錄節目，完全不要有機器朗讀感：\n\n"
                + dialogue_text
            )
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "multiSpeakerVoiceConfig": {
                            "speakerVoiceConfigs": [
                                {
                                    "speaker": SPEAKER_A,
                                    "voiceConfig": {
                                        "prebuiltVoiceConfig": {"voiceName": GEMINI_VOICE_A}
                                    },
                                },
                                {
                                    "speaker": SPEAKER_B,
                                    "voiceConfig": {
                                        "prebuiltVoiceConfig": {"voiceName": GEMINI_VOICE_B}
                                    },
                                },
                            ]
                        }
                    },
                },
            }
            try:
                resp = httpx.post(
                    url,
                    headers={
                        "Content-Type": "application/json",
                        "x-goog-api-key": api_key,
                    },
                    json=body,
                    timeout=180.0,
                )
            except Exception as exc:
                last_err = f"{model} 連線錯誤：{exc}"
                ok = False
                break

            if resp.status_code != 200:
                last_err = f"{model} HTTP {resp.status_code}: {resp.text[:300]}"
                ok = False
                break

            data = resp.json()
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            inline = None
            for p in parts:
                if isinstance(p, dict) and isinstance(p.get("inlineData"), dict):
                    inline = p["inlineData"]
                    break
            if not inline or not inline.get("data"):
                last_err = f"{model} 未回傳音訊 inlineData"
                ok = False
                break

            mime = str(inline.get("mimeType") or "")
            m_rate = re.search(r"rate=(\d+)", mime)
            if m_rate:
                sample_rate = int(m_rate.group(1))
            pcm_chunk = base64.b64decode(inline["data"])
            pcm_all.extend(pcm_chunk)
            # 段落間加入 320ms 自然呼吸空白
            if idx + 1 < len(groups):
                pcm_all.extend(b"\x00" * int(sample_rate * 2 * 0.32))

        if ok and pcm_all:
            duration = _pcm_to_mp3(bytes(pcm_all), out_mp3, sample_rate=sample_rate)
            return f"gemini-tts ({model})", duration

    raise RuntimeError(f"Gemini 原生 TTS 全部模型失敗：{last_err}")


async def _synthesize_edge_dual_tts(script: str, out_mp3: Path) -> tuple[str, float]:
    """雙台灣聲線交錯 edge-tts（自動備援，含自然換氣停頓與 ffmpeg 統一響度）。"""
    import edge_tts

    turns = parse_dialogue_turns(script)
    if not turns:
        raise RuntimeError("腳本無有效對話輪次")

    ffmpeg_bin = shutil.which("ffmpeg")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        seg_files: list[Path] = []
        raw_concat = bytearray()

        for idx, (speaker, text) in enumerate(turns):
            voice = EDGE_VOICE_A if speaker == SPEAKER_A else EDGE_VOICE_B
            last_exc: Exception | None = None
            seg_bytes = bytearray()
            for attempt in range(3):
                try:
                    communicate = edge_tts.Communicate(text=text, voice=voice)
                    part = bytearray()
                    async for msg in communicate.stream():
                        if msg.get("type") == "audio":
                            part.extend(msg["data"])
                    if not part:
                        raise RuntimeError("edge-tts 未回傳音訊資料")
                    seg_bytes = part
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    await asyncio.sleep(1.5 * (attempt + 1))
            if last_exc is not None:
                raise last_exc

            if ffmpeg_bin:
                seg_file = td_path / f"seg_{idx:03d}.mp3"
                seg_file.write_bytes(bytes(seg_bytes))
                seg_files.append(seg_file)
            else:
                raw_concat.extend(seg_bytes)

        tmp_mp3 = out_mp3.with_suffix(".mp3.tmp")
        if ffmpeg_bin and seg_files:
            # 產生 220ms 靜音段插在每次換人講話之間，大幅降低機器連讀感
            silence_mp3 = td_path / "pause.mp3"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=24000:cl=mono",
                    "-t",
                    "0.22",
                    "-q:a",
                    "9",
                    str(silence_mp3),
                ],
                capture_output=True,
                check=False,
            )
            list_file = td_path / "list.txt"
            entries_txt: list[str] = []
            for idx, seg in enumerate(seg_files):
                entries_txt.append(f"file '{seg.as_posix()}'")
                if idx + 1 < len(seg_files) and silence_mp3.is_file():
                    entries_txt.append(f"file '{silence_mp3.as_posix()}'")
            list_file.write_text("\n".join(entries_txt) + "\n", encoding="utf-8")

            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(list_file),
                    "-af",
                    "loudnorm=I=-16:TP=-1.5:LRA=11",
                    "-codec:a",
                    "libmp3lame",
                    "-b:a",
                    "96k",
                    str(tmp_mp3),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                tmp_mp3.unlink(missing_ok=True)
                raise RuntimeError(f"ffmpeg 合併失敗：{proc.stderr[-300:]}")
            os.replace(tmp_mp3, out_mp3)
        else:
            tmp_mp3.write_bytes(bytes(raw_concat))
            os.replace(tmp_mp3, out_mp3)

    char_count = len(re.sub(r"\s+", "", script))
    return "edge-tts-dual", max(30.0, char_count / 4.4)


def default_tts_synth(
    text: str, out_mp3: Path, tts_engine: str = "auto"
) -> tuple[str, float]:
    """合成雙人 Podcast MP3：auto 模式優先用 Gemini 原生真人感 TTS，失敗自動切換雙聲線 edge-tts。"""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    if tts_engine in {"auto", "gemini"}:
        try:
            return _synthesize_gemini_tts(text, out_mp3)
        except Exception as exc:
            if tts_engine == "gemini":
                raise
            print(f"提示：Gemini 原生 TTS 暫時無法使用，自動切換雙台灣聲線 edge-tts（{exc}）")
    return asyncio.run(_synthesize_edge_dual_tts(text, out_mp3))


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
    tts_engine: str = "auto",
    force: bool = False,
    keep_latest: int = 7,
    script_fn: Callable[[dict[str, Any], str], tuple[str, str]] = generate_script,
    tts_fn: Callable[[str, Path, str], tuple[str, float]] = default_tts_synth,
) -> Path:
    """為單期日報 JSON 產出雙人對談 MP3 與 metadata JSON，回傳 MP3 路徑。"""
    issue = json.loads(issue_json_path.read_text(encoding="utf-8"))
    issue_date = str(issue.get("date") or issue_json_path.stem).strip()
    picked = select_podcast_entries(issue)
    podcast_dir.mkdir(parents=True, exist_ok=True)

    mp3_path = podcast_dir / f"{issue_date}.mp3"
    meta_path = podcast_dir / f"{issue_date}.json"
    if mp3_path.is_file() and meta_path.is_file() and not force:
        return mp3_path

    script, used_backend = script_fn(issue, backend)
    used_tts, duration_sec = tts_fn(script, mp3_path, tts_engine)

    char_count = len(re.sub(r"\s+", "", script))
    size_bytes = mp3_path.stat().st_size if mp3_path.is_file() else 0
    meta = {
        "date": issue_date,
        "title": f"AI 每日日報雙人早報 {issue_date}",
        "voice": used_tts,
        "speakers": [SPEAKER_A, SPEAKER_B],
        "topic_count": len(picked),
        "backend": used_backend,
        "char_count": char_count,
        "duration_sec": max(30, int(round(duration_sec))),
        "bytes": size_bytes,
        "generated_at": datetime.now(TAIPEI_TZ).isoformat(),
        "script": script,
    }
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    prune_old_podcasts(podcast_dir, keep_latest=keep_latest)
    return mp3_path


def _find_latest_issue_json(output_dir: Path) -> Path | None:
    candidates = sorted(
        [p for p in output_dir.glob("*.json") if p.name != "feed.json"],
        reverse=True,
    )
    return candidates[0] if candidates else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="產出每日動態長度台灣雙人 AI 通勤 Podcast MP3")
    parser.add_argument("--date", default=None, help="指定日報日期 YYYY-MM-DD（預設最新一期）")
    parser.add_argument("--output-dir", default="output", help="日報 JSON 目錄")
    parser.add_argument(
        "--backend",
        choices=("gemini", "agy", "template"),
        default="gemini",
        help="口語腳本生成後端（失敗自動降級為 template）",
    )
    parser.add_argument(
        "--tts",
        choices=("auto", "gemini", "edge"),
        default="auto",
        help="語音引擎（auto 優先使用 Gemini 原生真人感雙人 TTS，失敗自動降級為雙台灣聲線 edge-tts）",
    )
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
        tts_engine=args.tts,
        force=args.force,
        keep_latest=args.keep_latest,
    )
    print(mp3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
