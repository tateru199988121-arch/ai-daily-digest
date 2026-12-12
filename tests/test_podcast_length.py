"""Podcast 四語目標字數範圍、過短腳本補寫機制與 TTS 失敗安全日誌的離線測試。"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import subprocess

import pytest

import cli.podcast as podcast


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _text_ok_response(text: str) -> _FakeResponse:
    return _FakeResponse(
        200,
        {"candidates": [{"content": {"parts": [{"text": text}]}}]},
    )


def _audio_ok_response(pcm_bytes: bytes) -> _FakeResponse:
    return _FakeResponse(
        200,
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/L16;codec=pcm;rate=24000",
                                    "data": base64.b64encode(pcm_bytes).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ]
        },
    )


def _make_dialogue(target_non_ws_chars: int, *, lang: str = "zh-TW") -> str:
    """產出精準非空白字數的 Maya／Liam 合法雙人對話腳本。"""
    unit = (
        "AImodelarchitectureanddeploymentimpactforengineersandeverydayusers."
        if lang == "en"
        else "人工智慧模型架構更新對台灣開發者與一般使用者的實務影響值得深入討論。"
    )
    lines: list[str] = []
    total = 0
    idx = 0
    while total < target_non_ws_chars:
        spk = "Maya" if idx % 2 == 0 else "Liam"
        prefix = f"{spk}："
        remaining = target_non_ws_chars - total - len(prefix)
        if remaining <= 0:
            # 把最後幾個字補到前一行，確保不產生空發言
            pad_char = "A" if lang == "en" else "論"
            lines[-1] = lines[-1] + pad_char * (target_non_ws_chars - total)
            total = target_non_ws_chars
            break
        chunk = (unit * ((remaining // len(unit)) + 1))[: min(remaining, 120)]
        line = prefix + chunk
        lines.append(line)
        total += len(line)
        idx += 1
    script = "\n".join(lines)
    assert podcast._script_char_count(script) == target_non_ws_chars
    return script


SAMPLE_ISSUE = {
    "date": "2026-12-12",
    "entries": [
        {
            "title": "開源推論引擎重大更新",
            "summary": "降低多代理部署延遲並改善記憶體使用率。",
            "category": "開源",
            "source": "rss:ithome_ai",
            "score": 9,
            "url": "https://example.com/1",
        },
        {
            "title": "雲端語音模型升級",
            "summary": "支援多語系雙人對話自然停頓。",
            "category": "模型",
            "source": "rss:openai",
            "score": 8,
            "url": "https://example.com/2",
        },
    ],
    "keywords": ["推論引擎", "語音模型"],
    "learn": {"title": "多代理快取設計", "summary": "實作低延遲推理管線。"},
}


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("zh-TW", (3500, 3800)),
        ("ja", (3950, 4250)),
        ("ko", (3750, 4050)),
        ("en", (7900, 8600)),
    ],
)
def test_target_char_range_new_ten_minute_specs(lang: str, expected: tuple[int, int]):
    for count in (1, 3, 5, 6, 9):
        assert podcast.target_char_range(count, lang=lang) == expected
    assert podcast.LANG_CONFIGS[lang]["char_ranges"] == (expected, expected, expected)


def test_prompts_require_target_length_and_keep_host_names():
    zh_prompt = (Path(podcast.__file__).resolve().parent.parent / "prompts" / "podcast.md").read_text(
        encoding="utf-8"
    )
    assert "target_length" in zh_prompt
    assert "寧可多不要少" in zh_prompt
    assert "Maya" in zh_prompt and "Liam" in zh_prompt

    for lang, cfg in podcast.LANG_CONFIGS.items():
        instr = cfg["script_instruction"]
        assert "target_length" in instr, f"{lang} 缺少 target_length 要求"
        assert cfg["speaker_a"] == "Maya"
        assert cfg["speaker_b"] == "Liam"


def test_expand_triggered_for_gemini_when_below_90_percent(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    short_body = _make_dialogue(2300)
    expanded_body = _make_dialogue(3650)

    prompts_sent: list[str] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        prompt = json["contents"][0]["parts"][0]["text"]
        prompts_sent.append(prompt)
        if len(prompts_sent) == 1:
            return _text_ok_response(f"TITLE: 開源推論引擎與語音模型\n{short_body}")
        return _text_ok_response(expanded_body)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="gemini", lang="zh-TW")

    assert used_backend == "gemini"
    assert len(prompts_sent) == 2
    # 第二次擴寫提示詞必須包含原腳本、目標字數與防灌水／防捏造規則
    expand_prompt = prompts_sent[1]
    assert "3500-3800 chars" in expand_prompt
    assert "3500～3800" in expand_prompt
    assert "Maya：" in expand_prompt and "Liam：" in expand_prompt
    assert "不要重複" in expand_prompt and "不要灌水" in expand_prompt
    assert "不要新增" in expand_prompt
    assert short_body[:80] in expand_prompt

    title, body = podcast.extract_title_and_script(script)
    assert title == "開源推論引擎與語音模型"
    assert podcast._script_char_count(body) == 3650


def test_expand_runs_at_most_once_even_if_still_under_threshold(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    short_body = _make_dialogue(2000)
    still_under_body = _make_dialogue(2900)  # 較長，但仍小於 3150

    call_count = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal call_count
        call_count += 1
        return _text_ok_response(short_body if call_count == 1 else still_under_body)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="gemini", lang="zh-TW")
    assert used_backend == "gemini"
    assert call_count == 2
    assert podcast._script_char_count(script) == 2900


def test_expand_triggered_for_agy_backend(monkeypatch):
    short_body = _make_dialogue(2200)
    expanded_body = _make_dialogue(3600)
    prompts_sent: list[str] = []

    def fake_run(cmd, **kwargs):
        # cmd: ["agy", "-p", prompt, ...]
        prompts_sent.append(cmd[2])
        resp_text = short_body if len(prompts_sent) == 1 else expanded_body
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps({"status": "SUCCESS", "response": resp_text}, ensure_ascii=False),
            stderr="",
        )

    monkeypatch.setattr(podcast.subprocess, "run", fake_run)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="agy", lang="zh-TW")
    assert used_backend == "agy"
    assert len(prompts_sent) == 2
    assert "3500-3800 chars" in prompts_sent[1]
    assert podcast._script_char_count(script) == 3600


@pytest.mark.parametrize(
    ("lang", "exact_90_pct"),
    [
        ("zh-TW", 3150),  # 3500 * 0.9
        ("en", 7110),  # 7900 * 0.9
    ],
)
def test_expand_not_triggered_when_at_or_above_90_percent(monkeypatch, lang: str, exact_90_pct: int):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    enough_body = _make_dialogue(exact_90_pct, lang=lang)
    call_count = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal call_count
        call_count += 1
        return _text_ok_response(enough_body)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="gemini", lang=lang)
    assert used_backend == "gemini"
    assert call_count == 1
    assert podcast._script_char_count(script) == exact_90_pct


def test_expand_failure_keeps_original_script_for_gemini_and_agy(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    short_body = _make_dialogue(2100)

    # gemini：第二次擴寫失敗 → 保留原稿且不降級為 template
    gemini_calls = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal gemini_calls
        gemini_calls += 1
        if gemini_calls == 1:
            return _text_ok_response(f"TITLE: 原標題\n{short_body}")
        raise RuntimeError("simulated timeout")

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="gemini", lang="zh-TW")
    assert used_backend == "gemini"
    assert script == f"TITLE: 原標題\n{short_body}"

    # agy：第二次擴寫回傳非 0 結束碼 → 保留原稿且不降級為 template
    agy_calls = 0

    def fake_run(cmd, **kwargs):
        nonlocal agy_calls
        agy_calls += 1
        if agy_calls == 1:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps({"status": "SUCCESS", "response": short_body}, ensure_ascii=False),
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="failed")

    monkeypatch.setattr(podcast.subprocess, "run", fake_run)

    agy_script, agy_backend = podcast.generate_script(SAMPLE_ISSUE, backend="agy", lang="zh-TW")
    assert agy_backend == "agy"
    assert agy_script == short_body


def test_expand_shorter_result_keeps_original_script(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    orig_body = _make_dialogue(2200)
    shorter_body = _make_dialogue(1500)

    calls = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal calls
        calls += 1
        return _text_ok_response(orig_body if calls == 1 else shorter_body)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="gemini", lang="zh-TW")
    assert used_backend == "gemini"
    assert calls == 2
    assert script == orig_body


def test_expand_invalid_format_keeps_original_script(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    orig_body = _make_dialogue(2200)
    bad_format_long = "這是一整段沒有講者標記的長篇散文。" * 250

    calls = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal calls
        calls += 1
        return _text_ok_response(orig_body if calls == 1 else bad_format_long)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="gemini", lang="zh-TW")
    assert used_backend == "gemini"
    assert calls == 2
    assert script == orig_body


def test_template_backend_never_triggers_expansion(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("template 後端不應呼叫任何 LLM 或補寫")

    monkeypatch.setattr(podcast, "_script_via_gemini", fail_if_called)
    monkeypatch.setattr(podcast, "_script_via_agy", fail_if_called)
    monkeypatch.setattr(podcast, "_expand_script_if_short", fail_if_called)

    script, used_backend = podcast.generate_script(SAMPLE_ISSUE, backend="template", lang="zh-TW")
    assert used_backend == "template"
    assert len(script) > 0


def test_tts_failure_logs_reason_without_leaking_api_key_or_headers(monkeypatch, tmp_path, capsys):
    fake_secret = "AIzaSyFAKE_SECRET_KEY_1234567890"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)

    dialogue = (
        "Maya：早安，本節目由 AI 語音為您播報，我是 Maya。\n"
        "Liam：早安，我是 Liam，來聊聊今天的 AI 新聞。"
    )
    pcm = b"\x01\x02" * 2400

    def fake_post(url, headers=None, json=None, timeout=None):
        if "gemini-3.8-flash-lite-tts" in url:
            leaky_body = (
                f"Model not found for ?key=QUERY_SECRET_999 "
                f"x-goog-api-key: HEADER_SECRET_888 "
                f"Authorization: Bearer BEARER_SECRET_777 "
                f"raw={fake_secret} "
                + ("X" * 260)
                + "TAIL_SHOULD_BE_TRUNCATED"
            )
            return _FakeResponse(404, text=leaky_body)
        if "gemini-3.8-flash-tts" in url:
            raise RuntimeError(
                f"connect failed https://example.test/v1?api_key=CONN_SECRET_666 "
                f"x-goog-api-key={fake_secret}"
            )
        return _audio_ok_response(pcm)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)
    monkeypatch.setattr(
        podcast,
        "_pcm_to_mp3",
        lambda pcm_bytes, out_mp3, sample_rate=24000: (out_mp3.write_bytes(b"MP3") and 0.0) or 0.1,
    )

    voice, _ = podcast._synthesize_gemini_tts(dialogue, tmp_path / "safe.mp3", lang="zh-TW")
    assert voice == "gemini-tts (gemini-3.1-flash-tts-preview)"

    out = capsys.readouterr().out
    assert "gemini-3.8-flash-lite-tts" in out
    assert "HTTP 404" in out
    assert "gemini-3.8-flash-tts" in out
    assert "連線錯誤" in out
    assert "TAIL_SHOULD_BE_TRUNCATED" not in out

    for forbidden in (
        fake_secret,
        "QUERY_SECRET_999",
        "HEADER_SECRET_888",
        "BEARER_SECRET_777",
        "CONN_SECRET_666",
    ):
        assert forbidden not in out


def test_tts_all_models_fail_error_also_redacts_key(monkeypatch, tmp_path, capsys):
    fake_secret = "AIzaSyANOTHER_SECRET_9876543210"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)

    dialogue = "Maya：早安，我是 Maya。\nLiam：早安，我是 Liam。"

    def fake_post(url, headers=None, json=None, timeout=None):
        return _FakeResponse(429, text=f"quota exceeded key={fake_secret} ?key=URLKEY_ABC")

    monkeypatch.setattr(podcast.httpx, "post", fake_post)

    with pytest.raises(RuntimeError) as exc_info:
        podcast._synthesize_gemini_tts(dialogue, tmp_path / "fail.mp3", lang="zh-TW")

    err_msg = str(exc_info.value)
    out = capsys.readouterr().out
    assert "HTTP 429" in err_msg
    assert fake_secret not in err_msg
    assert "URLKEY_ABC" not in err_msg
    assert fake_secret not in out
    assert "URLKEY_ABC" not in out
