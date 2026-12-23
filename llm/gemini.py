"""Gemini REST API 摘要器（使用既有 httpx，零額外套件，適用 GitHub Actions 雲端排程）。"""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
import os
import re
import time
from decimal import Decimal, InvalidOperation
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
LOGGER = logging.getLogger(__name__)
SLOW_REQUEST_SECONDS = 90.0


def configure_logging() -> None:
    """CLI 顯示各批 Gemini 結構化紀錄，其他套件維持預設日誌等級。"""
    logging.basicConfig()
    LOGGER.setLevel(logging.INFO)


def _configured_amount(name: str) -> Decimal | None:
    try:
        value = Decimal(os.environ.get(name, ""))
    except InvalidOperation:
        return None
    return value if value.is_finite() and value >= 0 else None


def _token_count(usage: dict, key: str) -> int | None:
    value = usage.get(key)
    return value if type(value) is int and value >= 0 else None


def _model_label(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", value):
        return value
    return None


def _default_http_post(url: str, headers: dict, body: dict) -> tuple[int, dict]:
    response = httpx.post(url, headers=headers, json=body, timeout=DEFAULT_TIMEOUT)
    try:
        data = response.json()
    except ValueError:
        data = {}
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

    def _call_model(self, instruction: str, data: str, batch_size: int) -> str:
        if not self.api_key:
            raise RuntimeError("缺少 GEMINI_API_KEY 環境變數，無法呼叫 Gemini API")

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        body = {
            "systemInstruction": {"parts": [{"text": instruction}]},
            "contents": [{"role": "user", "parts": [{"text": data}]}],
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
        attempts = 0
        started = time.monotonic()
        for model_idx, model_name in enumerate(models_to_try):
            url = GEMINI_ENDPOINT.format(model=model_name)
            max_attempts = 3 if model_idx == 0 else 2
            for attempt in range(max_attempts):
                attempts += 1
                try:
                    status, payload = self.http_post(url, headers, body)
                except Exception:
                    last_err = "傳輸失敗"
                    self._log_request(model_name, attempts, started, batch_size, None, {})
                    if attempt < max_attempts - 1:
                        self.sleep_fn(2.0 * (attempt + 1))
                        continue
                    break

                payload = payload if isinstance(payload, dict) else {}
                self._log_request(model_name, attempts, started, batch_size, status, payload)
                if status in RETRYABLE_STATUSES:
                    last_err = f"HTTP {status}"
                    if attempt < max_attempts - 1:
                        self.sleep_fn(5.0 * (attempt + 1))
                        continue
                    break

                if status == 404 and model_idx < len(models_to_try) - 1:
                    last_err = "HTTP 404"
                    break

                if status != 200:
                    raise RuntimeError(f"Gemini API 回傳 HTTP {status}")

                candidates = payload.get("candidates")
                if not isinstance(candidates, list) or not candidates:
                    raise RuntimeError("Gemini API 回應缺少 candidates")
                candidate = candidates[0]
                content = candidate.get("content") if isinstance(candidate, dict) else None
                parts = content.get("parts") if isinstance(content, dict) else None
                if not isinstance(parts, list):
                    raise RuntimeError("Gemini API 回應缺少文字 parts")
                texts = [
                    p.get("text", "")
                    for p in parts
                    if isinstance(p, dict) and isinstance(p.get("text"), str)
                ]
                reply = "".join(texts).strip()
                if not reply:
                    raise RuntimeError("Gemini API 回應內容為空")
                return reply

        raise RuntimeError(f"Gemini API 重試與備援模型切換後仍失敗：{last_err}")

    def _log_request(
        self, model: str, attempts: int, started: float, batch_size: int,
        status: int | None, payload: dict,
    ) -> None:
        usage = payload.get("usageMetadata")
        usage = usage if isinstance(usage, dict) else {}
        prompt_tokens = _token_count(usage, "promptTokenCount")
        output_tokens = _token_count(usage, "candidatesTokenCount")
        thinking_tokens = _token_count(usage, "thoughtsTokenCount")
        elapsed = time.monotonic() - started

        # 僅對操作方指定的模型估價，未知模型或用量回報 null。
        actual_model = _model_label(payload.get("modelVersion")) or _model_label(model)
        priced_model = os.environ.get("GEMINI_PRICED_MODEL")
        estimate = None
        if priced_model is not None and priced_model == actual_model:
            input_rate = _configured_amount("GEMINI_INPUT_USD_PER_MILLION")
            output_rate = _configured_amount("GEMINI_OUTPUT_USD_PER_MILLION")
            if (
                input_rate is not None and output_rate is not None
                and prompt_tokens is not None and output_tokens is not None
            ):
                estimate = (
                    prompt_tokens * input_rate + (output_tokens + (thinking_tokens or 0)) * output_rate
                ) / 1_000_000
        budget = _configured_amount("GEMINI_REQUEST_WARN_USD")
        slow = elapsed >= SLOW_REQUEST_SECONDS
        over_budget = estimate is not None and budget is not None and estimate >= budget
        level = logging.WARNING if slow or over_budget else logging.INFO
        LOGGER.log(level, "%s", json.dumps({
            "event": "gemini_request",
            "requested_model": _model_label(self.model),
            "attempted_model": _model_label(model),
            "actual_model": actual_model,
            "status": status,
            "attempts": attempts,
            "batch_size": batch_size,
            "elapsed_seconds": round(elapsed, 3),
            "prompt_tokens": prompt_tokens,
            "output_tokens": output_tokens,
            "thinking_tokens": thinking_tokens,
            "estimated_usd": str(estimate) if estimate is not None else None,
            "slow": slow,
            "over_budget": over_budget,
        }))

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
        reply = self._call_model(template, json.dumps(data, ensure_ascii=False), len(batch))
        try:
            raw = json.loads(reply[reply.index("{") : reply.rindex("}") + 1])
        except (ValueError, TypeError, AttributeError) as exc:
            raise RuntimeError("Gemini 回覆無法解析為 JSON") from exc
        if not isinstance(raw, dict):
            raise RuntimeError("Gemini 回覆必須是 JSON 物件")
        quality: dict[str, int | float] = {}
        result = apply_llm_result(batch, raw, quality=quality)
        LOGGER.info("%s", json.dumps({"event": "analysis_quality", **quality}))
        return result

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
