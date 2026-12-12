"""Gemini TTS 模型順序、降級備援、環境變數覆寫與 3.8 格式相容的離線測試。"""

from __future__ import annotations

import base64
import io
from pathlib import Path
import wave

import pytest

import cli.podcast as podcast


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def _make_wav_bytes(pcm_frames: bytes, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_frames)
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict:
        return self._payload


def _audio_ok_response(audio_bytes: bytes, mime_type: str) -> _FakeResponse:
    return _FakeResponse(
        200,
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": mime_type,
                                    "data": base64.b64encode(audio_bytes).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ]
        },
    )


def _model_from_url(url: str) -> str:
    # https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent
    part = url.split("/models/", 1)[1]
    return part.split(":", 1)[0]


SAMPLE_DIALOGUE = (
    "Maya：早安，歡迎收聽 AI 每日日報，本節目由 AI 語音為您播報，我是 Maya。\n"
    "Liam：早安，我是 Liam，今天帶大家快速掌握最新的 AI 模型與工具動態。"
)


def test_default_gemini_tts_model_order(monkeypatch):
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    assert podcast.DEFAULT_GEMINI_TTS_MODELS == (
        "gemini-3.8-flash-lite-tts",
        "gemini-3.8-flash-tts",
        "gemini-3.1-flash-tts-preview",
    )
    assert "gemini-2.5-flash-preview-tts" not in podcast.DEFAULT_GEMINI_TTS_MODELS
    assert podcast._resolve_gemini_tts_models() == podcast.DEFAULT_GEMINI_TTS_MODELS


def test_fallback_on_429_to_38_flash_tts_with_wav_and_speech_metadata(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)

    called_models: list[str] = []
    captured_bodies: dict[str, dict] = {}
    pcm_payload = b"\x01\x02" * 4800  # 0.2s @ 24kHz 16-bit mono
    wav_payload = _make_wav_bytes(pcm_payload, sample_rate=24000)

    def fake_post(url, headers=None, json=None, timeout=None):
        model = _model_from_url(url)
        called_models.append(model)
        captured_bodies[model] = json
        if model == "gemini-3.8-flash-lite-tts":
            return _FakeResponse(429, text="RESOURCE_EXHAUSTED")
        if model == "gemini-3.8-flash-tts":
            return _audio_ok_response(wav_payload, "audio/wav")
        raise AssertionError(f"不應呼叫後續模型：{model}")

    captured_pcm: dict[str, object] = {}

    def fake_pcm_to_mp3(pcm_bytes: bytes, out_mp3: Path, sample_rate: int = 24000) -> float:
        captured_pcm["bytes"] = pcm_bytes
        captured_pcm["sample_rate"] = sample_rate
        out_mp3.write_bytes(b"FAKEMP3")
        return len(pcm_bytes) / float(sample_rate * 2)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)
    monkeypatch.setattr(podcast, "_pcm_to_mp3", fake_pcm_to_mp3)

    out_mp3 = tmp_path / "out.mp3"
    voice, duration = podcast._synthesize_gemini_tts(SAMPLE_DIALOGUE, out_mp3, lang="zh-TW")

    assert called_models == ["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]
    assert voice == "gemini-tts (gemini-3.8-flash-tts)"
    assert duration == pytest.approx(0.2)
    # 確認 RIFF WAV 檔頭已正確剝離為純 PCM
    assert captured_pcm["bytes"] == pcm_payload
    assert captured_pcm["sample_rate"] == 24000
    assert not captured_pcm["bytes"].startswith(b"RIFF")

    # 確認 3.8 請求採用 speechMetadata 並維持 Maya(Aoede)/Liam(Puck) 雙人設定
    body = captured_bodies["gemini-3.8-flash-tts"]
    parts = body["contents"][0]["parts"]
    assert len(parts) == 2
    assert parts[0]["speechMetadata"]["speaker"] == "Maya"
    assert parts[1]["speechMetadata"]["speaker"] == "Liam"
    assert "style" in parts[0]["speechMetadata"]
    speaker_cfgs = body["generationConfig"]["speechConfig"]["multiSpeakerVoiceConfig"][
        "speakerVoiceConfigs"
    ]
    assert [
        (c["speaker"], c["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"])
        for c in speaker_cfgs
    ] == [("Maya", "Aoede"), ("Liam", "Puck")]


def test_fallback_on_404_and_deprecated_410_to_31_preview_pcm(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)

    called_models: list[str] = []
    captured_bodies: dict[str, dict] = {}
    raw_pcm = b"\x05\x06" * 2400

    def fake_post(url, headers=None, json=None, timeout=None):
        model = _model_from_url(url)
        called_models.append(model)
        captured_bodies[model] = json
        if model == "gemini-3.8-flash-lite-tts":
            return _FakeResponse(404, text="Model not found")
        if model == "gemini-3.8-flash-tts":
            return _FakeResponse(410, text="Model retired/deprecated")
        if model == "gemini-3.1-flash-tts-preview":
            return _audio_ok_response(raw_pcm, "audio/L16;codec=pcm;rate=24000")
        raise AssertionError(f"未預期模型：{model}")

    def fake_pcm_to_mp3(pcm_bytes: bytes, out_mp3: Path, sample_rate: int = 24000) -> float:
        assert pcm_bytes == raw_pcm
        assert sample_rate == 24000
        out_mp3.write_bytes(b"FAKEMP3")
        return 0.1

    monkeypatch.setattr(podcast.httpx, "post", fake_post)
    monkeypatch.setattr(podcast, "_pcm_to_mp3", fake_pcm_to_mp3)

    voice, _ = podcast._synthesize_gemini_tts(SAMPLE_DIALOGUE, tmp_path / "out.mp3", lang="zh-TW")

    assert called_models == [
        "gemini-3.8-flash-lite-tts",
        "gemini-3.8-flash-tts",
        "gemini-3.1-flash-tts-preview",
    ]
    assert voice == "gemini-tts (gemini-3.1-flash-tts-preview)"
    # 舊版 3.1 維持單一純文字 part 格式
    legacy_parts = captured_bodies["gemini-3.1-flash-tts-preview"]["contents"][0]["parts"]
    assert len(legacy_parts) == 1
    assert "speechMetadata" not in legacy_parts[0]
    assert "Maya:" in legacy_parts[0]["text"]
    assert "Liam:" in legacy_parts[0]["text"]


def test_all_gemini_models_fail_falls_back_to_edge_tts(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)

    called_models: list[str] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        model = _model_from_url(url)
        called_models.append(model)
        status = {
            "gemini-3.8-flash-lite-tts": 429,
            "gemini-3.8-flash-tts": 404,
            "gemini-3.1-flash-tts-preview": 410,
        }[model]
        return _FakeResponse(status, text=f"failed {model}")

    edge_called: list[str] = []

    async def fake_edge_tts(script: str, out_mp3: Path, lang: str = "zh-TW") -> tuple[str, float]:
        edge_called.append(lang)
        out_mp3.write_bytes(b"FAKEEDGEMP3")
        return f"edge-tts-dual ({lang})", 60.0

    monkeypatch.setattr(podcast.httpx, "post", fake_post)
    monkeypatch.setattr(podcast, "_synthesize_edge_dual_tts", fake_edge_tts)

    out_mp3 = tmp_path / "fallback.mp3"
    voice, duration = podcast.default_tts_synth(
        SAMPLE_DIALOGUE, out_mp3, tts_engine="auto", lang="zh-TW"
    )

    assert called_models == [
        "gemini-3.8-flash-lite-tts",
        "gemini-3.8-flash-tts",
        "gemini-3.1-flash-tts-preview",
    ]
    assert edge_called == ["zh-TW"]
    assert voice == "edge-tts-dual (zh-TW)"
    assert duration == 60.0
    assert out_mp3.read_bytes() == b"FAKEEDGEMP3"

    # 若明確指定 tts_engine="gemini"，全部失敗應直接拋錯不轉 edge-tts
    with pytest.raises(RuntimeError, match="Gemini 原生 TTS 全部模型失敗"):
        podcast.default_tts_synth(SAMPLE_DIALOGUE, tmp_path / "strict.mp3", tts_engine="gemini")


def test_env_var_gemini_tts_model_override_and_dedup(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")

    # 覆寫為已在預設清單內的模型：應優先嘗試且不重複呼叫
    monkeypatch.setenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    assert podcast._resolve_gemini_tts_models() == (
        "gemini-3.8-flash-tts",
        "gemini-3.8-flash-lite-tts",
        "gemini-3.1-flash-tts-preview",
    )

    called_models: list[str] = []
    wav_payload = _make_wav_bytes(b"\x03\x04" * 1200, sample_rate=24000)

    def fake_post(url, headers=None, json=None, timeout=None):
        model = _model_from_url(url)
        called_models.append(model)
        if model == "gemini-3.8-flash-tts":
            return _FakeResponse(429, text="quota exceeded")
        return _audio_ok_response(wav_payload, "audio/wav")

    monkeypatch.setattr(podcast.httpx, "post", fake_post)
    monkeypatch.setattr(
        podcast,
        "_pcm_to_mp3",
        lambda pcm, out, sample_rate=24000: (out.write_bytes(b"MP3") and 0.0) or 0.05,
    )

    voice, _ = podcast._synthesize_gemini_tts(SAMPLE_DIALOGUE, tmp_path / "override.mp3")
    assert called_models == ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
    assert voice == "gemini-tts (gemini-3.8-flash-lite-tts)"

    # 覆寫為自訂新模型 ID：應置於最前並保留完整備援清單
    monkeypatch.setenv("GEMINI_TTS_MODEL", "gemini-3.9-flash-tts")
    assert podcast._resolve_gemini_tts_models() == (
        "gemini-3.9-flash-tts",
        "gemini-3.8-flash-lite-tts",
        "gemini-3.8-flash-tts",
        "gemini-3.1-flash-tts-preview",
    )


def test_ten_minute_zh_script_grouping_and_inter_group_silence(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)

    # 建構約 3300 字（10 分鐘節目上限）的 Maya／Liam 雙人對話
    lines = []
    for idx in range(30):
        spk = "Maya" if idx % 2 == 0 else "Liam"
        lines.append(f"{spk}：第{idx:02d}段新聞重點討論，" + "人工智慧技術持續快速演進影響全球產業與開發者生態。" * 4)
    long_script = "\n".join(lines)
    turns = podcast.parse_dialogue_turns(long_script, lang="zh-TW")
    total_chars = sum(len(t) for _, t in turns)
    assert 3000 <= total_chars <= 3500

    groups = podcast._group_turns_for_tts(turns, max_chars=850)
    assert len(groups) >= 4
    for grp in groups:
        grp_chars = sum(len(t) for _, t in grp)
        assert grp_chars <= 850

    # 模擬多段 WAV 回傳，驗證段間 0.32 秒靜音與無殘留 RIFF 檔頭
    chunk_pcm = b"\x11\x22" * 2400
    chunk_wav = _make_wav_bytes(chunk_pcm, sample_rate=24000)
    req_count = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal req_count
        req_count += 1
        return _audio_ok_response(chunk_wav, "audio/wav")

    combined_pcm: dict[str, bytes] = {}

    def fake_pcm_to_mp3(pcm_bytes: bytes, out_mp3: Path, sample_rate: int = 24000) -> float:
        combined_pcm["data"] = pcm_bytes
        out_mp3.write_bytes(b"MP3")
        return len(pcm_bytes) / float(sample_rate * 2)

    monkeypatch.setattr(podcast.httpx, "post", fake_post)
    monkeypatch.setattr(podcast, "_pcm_to_mp3", fake_pcm_to_mp3)

    podcast._synthesize_gemini_tts(long_script, tmp_path / "long.mp3", lang="zh-TW")

    assert req_count == len(groups)
    silence_len = int(24000 * 2 * 0.32)
    expected_len = len(groups) * len(chunk_pcm) + (len(groups) - 1) * silence_len
    assert len(combined_pcm["data"]) == expected_len
    assert b"RIFF" not in combined_pcm["data"]
