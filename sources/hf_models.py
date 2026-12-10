"""Hugging Face 熱門開源模型來源（官方公開 API，免金鑰）。"""

from collections.abc import Callable
from datetime import datetime

from core.models import Item, ParseResult
from core.timewindow import parse_time

HF_MODELS_URL = "https://huggingface.co/api/models"


def parse_hf_models(payload: list) -> ParseResult:
    items: list[Item] = []
    skipped = 0
    if not isinstance(payload, list):
        return ParseResult([], 1)

    for entry in payload:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        model_id = entry.get("id") or entry.get("modelId")
        created_at = entry.get("createdAt")
        if not model_id or not created_at:
            skipped += 1
            continue
        try:
            published_at = parse_time(created_at)
        except ValueError:
            skipped += 1
            continue

        likes = entry.get("likes") or 0
        downloads = entry.get("downloads") or 0
        pipeline_tag = entry.get("pipeline_tag") or ""
        library = entry.get("library_name") or ""
        author = model_id.split("/", 1)[0] if "/" in model_id else ""

        details = [f"❤ {likes:,}", f"↓ {downloads:,}"]
        if pipeline_tag:
            details.append(pipeline_tag)
        if library:
            details.append(library)
        excerpt = f"Hugging Face 熱門開源模型 {model_id}（{' · '.join(details)}）"

        items.append(
            Item(
                source="hf_models",
                url=f"https://huggingface.co/{model_id}",
                title=f"HF 熱門模型：{model_id}",
                published_at=published_at,
                author=author,
                text_excerpt=excerpt,
                engagement=int(likes) if isinstance(likes, (int, float)) else 0,
            )
        )
    return ParseResult(items, skipped)


class HfModelsSource:
    name = "hf_models"

    def __init__(
        self,
        http_get_json: Callable[[str, dict], dict | list],
        *,
        max_items: int = 5,
    ):
        self.http_get_json = http_get_json
        self.max_items = max_items

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        payload = self.http_get_json(
            HF_MODELS_URL,
            {"sort": "trendingScore", "direction": "-1", "limit": 30},
        )
        parsed = parse_hf_models(payload)
        in_range = [item for item in parsed.items if item.published_at >= since]
        return in_range[: self.max_items]
