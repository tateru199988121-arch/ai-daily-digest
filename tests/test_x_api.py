"""sources/x_api.py 的規格測試。"""

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "x_api_sample.json"


def test_parse_x_response_fixture():
    """對應需求：「推特的消息跑得最快」「x的話先用api吧」。
    期望值：fixture 含 3 則貼文（2 則正常、1 則 author_id 不在 includes.users）→
    回傳 2 則 items、skipped=1；
    第一則 source="x"、url="https://x.com/openai/status/1001"、author="@openai"、
    engagement=10+5+2+1=18、published_at=2026-12-08T18:00Z；
    第二則 text 超過 100 字，title 只取前 100 字。
    """
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    from sources.x_api import parse_x_response

    result = parse_x_response(payload)
    assert len(result.items) == 2
    assert result.skipped == 1

    first = result.items[0]
    assert first.source == "x"
    assert first.url == "https://x.com/openai/status/1001"
    assert first.author == "@openai"
    assert first.title == "GPT-6 preview is live today for developers."
    assert first.text_excerpt == "GPT-6 preview is live today for developers."
    assert first.engagement == 18
    assert first.published_at == datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)

    second = result.items[1]
    assert second.url == "https://x.com/sama/status/1002"
    assert second.author == "@sama"
    assert len(second.title) == 100
    assert second.title == payload["data"][1]["text"][:100]
    assert second.engagement == 128
    assert second.published_at == datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def test_parse_x_response_no_data_key():
    """對應需求：「x的話先用api吧」（無新貼文邊界）。
    期望值：payload 為 {"meta": {"result_count": 0}}（沒有 data 鍵）→ items=[]、skipped=0。
    """
    from sources.x_api import parse_x_response

    result = parse_x_response({"meta": {"result_count": 0}})
    assert result.items == []
    assert result.skipped == 0


def test_parse_x_response_missing_id_or_created_at_skipped():
    """對應需求：「欄位缺漏的單則略過並計數，不拖垮整批」。
    期望值：缺 id 的貼文與缺 created_at 的貼文各略過 1 則，共 skipped=2、items=[]。
    """
    from sources.x_api import parse_x_response

    payload = {
        "data": [
            {
                "text": "Missing id",
                "author_id": "u1",
                "created_at": "2026-12-08T18:00:00Z",
                "public_metrics": {},
            },
            {
                "id": "2002",
                "text": "Missing created_at",
                "author_id": "u1",
                "public_metrics": {},
            },
        ],
        "includes": {"users": [{"id": "u1", "username": "openai"}]},
    }

    result = parse_x_response(payload)
    assert result.items == []
    assert result.skipped == 2


def test_x_api_source_fetch_filters_by_since():
    """對應需求：「可以聽到昨天或是台灣時間凌晨時有什麼最新消息」「x的話先用api吧」。
    期望值：fixture 中貼文時間為 18:00Z 與 12:00Z；當 since=2026-12-08T15:00Z 時，
    只回傳 published_at >= since 的 18:00Z 那一則（id=1001）。
    """
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    from sources.x_api import XApiSource

    source = XApiSource(
        http_get=lambda url, params: payload,
        list_id="list-ai-1",
        month_spent=Decimal("0"),
        today_spent=Decimal("0"),
        monthly_budget=Decimal("20"),
        price_per_post=Decimal("0.005"),
        days_in_month=31,
    )
    since = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    items = source.fetch(since)

    assert len(items) == 1
    assert items[0].url == "https://x.com/openai/status/1001"
