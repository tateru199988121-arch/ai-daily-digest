"""Gemini REST API 摘要器（使用既有 httpx，零額外套件，適用 GitHub Actions 雲端排程）。"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
import time
from pathlib import Path

import httpx

from core.analysis import Analysis, apply_llm_result
from core.models import DigestEntry, Item

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash")
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
DEFAULT_BATCH_SIZE = 25
DEFAULT_TIMEOUT = 120.0
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def _default_http_post(url: str, headers: dict, body: dict) -> tuple[int, dict]:
    response = httpx.post(url, headers=headers, json=body, timeout=DEFAULT_TIMEOUT)
    try:
        data = response.json()
    except ValueError:
        data = {"raw": response.text[:500]}
    return response.status_code, data


class GeminiSummarizer:
    """呼叫 Google Gemini API 進行批次中文摘要、分類與重要度評分。"""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        http_post: Callable[[str, dict, dict], tuple[int, dict]] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ):
        self.api_key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
        self.batch_size = max(1, int(batch_size))
        self.http_post = http_post if http_post is not None else _default_http_post
        self.sleep_fn = sleep_fn

    def _call_model(self, prompt: str) -> str:
        if not self.api_key:
            raise RuntimeError("缺少 GEMINI_API_KEY 環境變數，無法呼叫 Gemini API")

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }

        models_to_try: list[str] = [self.model]
        for fb in FALLBACK_GEMINI_MODELS:
            if fb not in models_to_try:
                models_to_try.append(fb)

        last_err = ""
        for model_idx, model_name in enumerate(models_to_try):
            url = GEMINI_ENDPOINT.format(model=model_name)
            max_attempts = 3 if model_idx == 0 else 2
            for attempt in range(max_attempts):
                try:
                    status, payload = self.http_post(url, headers, body)
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                    if attempt < max_attempts - 1:
                        self.sleep_fn(2.0 * (attempt + 1))
                        continue
                    break

                if status in RETRYABLE_STATUSES:
                    last_err = f"HTTP {status} ({model_name}): {payload}"
                    if attempt < max_attempts - 1:
                        self.sleep_fn(5.0 * (attempt + 1))
                        continue
                    break

                if status == 404 and model_idx < len(models_to_try) - 1:
                    last_err = f"HTTP 404 ({model_name}): {payload}"
                    break

                if status != 200:
                    raise RuntimeError(f"Gemini API 回傳 HTTP {status}：{payload}")

                candidates = payload.get("candidates") if isinstance(payload, dict) else None
                if not isinstance(candidates, list) or not candidates:
                    raise RuntimeError(f"Gemini API 回應缺少 candidates：{payload}")
                parts = candidates[0].get("content", {}).get("parts", [])
                texts = [
                    p.get("text", "")
                    for p in parts
                    if isinstance(p, dict) and isinstance(p.get("text"), str)
                ]
                reply = "".join(texts).strip()
                if not reply:
                    raise RuntimeError(f"Gemini API 回應內容為空：{payload}")
                return reply

        raise RuntimeError(f"Gemini API 重試與備援模型切換後仍失敗：{last_err}")

    def _analyze_batch(
        self, template: str, batch: list[Item]
    ) -> tuple[list[Analysis], DigestEntry | None]:
        data = [
            {
                "id": index,
                "source": item.source,
                "title": item.title,
                "excerpt": item.text_excerpt[:300],
            }
            for index, item in enumerate(batch)
        ]
        reply = self._call_model(
            template + "\n\n輸入資料：\n" + json.dumps(data, ensure_ascii=False)
        )
        try:
            raw = json.loads(reply[reply.index("{") : reply.rindex("}") + 1])
        except (ValueError, TypeError, AttributeError) as exc:
            raise RuntimeError("Gemini 回覆無法解析為 JSON") from exc
        if not isinstance(raw, dict):
            raise RuntimeError("Gemini 回覆必須是 JSON 物件")
        return apply_llm_result(batch, raw)

    def analyze(self, items: list[Item]) -> tuple[list[Analysis], DigestEntry | None]:
        if not items:
            return [], None

        template = (
            Path(__file__).resolve().parent.parent / "prompts" / "digest.md"
        ).read_text(encoding="utf-8")

        if len(items) <= self.batch_size:
            return self._analyze_batch(template, items)

        all_analyses: list[Analysis] = []
        picked_learn: DigestEntry | None = None
        for offset in range(0, len(items), self.batch_size):
            batch = items[offset : offset + self.batch_size]
            batch_analyses, batch_learn = self._analyze_batch(template, batch)
            for analysis in batch_analyses:
                shifted_ref = (
                    analysis.same_event_as + offset
                    if analysis.same_event_as is not None
                    else None
                )
                all_analyses.append(
                    Analysis(
                        entry=analysis.entry,
                        keywords=analysis.keywords,
                        same_event_as=shifted_ref,
                    )
                )
            if picked_learn is None and batch_learn is not None:
                picked_learn = batch_learn
        return all_analyses, picked_learn
