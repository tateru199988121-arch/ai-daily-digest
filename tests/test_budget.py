"""core/budget.py 與 XApiSource 預算保護的規格測試。"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest


@pytest.mark.parametrize(
    ("month_spent", "today_spent", "days_in_month", "expected"),
    [
        (Decimal("0"), Decimal("0"), 31, 129),
        (Decimal("19.9"), Decimal("0"), 31, 20),
        (Decimal("0.645"), Decimal("0.645"), 31, 0),
        (Decimal("20"), Decimal("0"), 31, 0),
        (Decimal("25"), Decimal("0"), 31, 0),
        (Decimal("0"), Decimal("0"), 30, 133),
    ],
)
def test_posts_allowed_spec_table(month_spent, today_spent, days_in_month, expected):
    """對應需求：「x的話先用api吧 然後要確保他不會超出用量」。
    期望值：月預算 20、單價 0.005，依規格表計算 min(月剩餘, 20/days - today_spent) / 0.005 無條件捨去且最小為 0：
    (0,0,31)→129、(19.9,0,31)→20、(0.645,0.645,31)→0、(20,0,31)→0、(25,0,31)→0、(0,0,30)→133。
    """
    from core.budget import posts_allowed

    result = posts_allowed(
        month_spent=month_spent,
        today_spent=today_spent,
        monthly_budget=Decimal("20"),
        price_per_post=Decimal("0.005"),
        days_in_month=days_in_month,
    )
    assert result == expected


@pytest.mark.parametrize("bad_price", [Decimal("0"), Decimal("-0.005")])
def test_posts_allowed_non_positive_price_raises_value_error(bad_price):
    """對應需求：「要確保他不會超出用量」（異常單價保護）。
    期望值：price_per_post <= 0（如 0 或負數）必須拋出 ValueError。
    """
    from core.budget import posts_allowed

    with pytest.raises(ValueError):
        posts_allowed(
            month_spent=Decimal("0"),
            today_spent=Decimal("0"),
            monthly_budget=Decimal("20"),
            price_per_post=bad_price,
            days_in_month=31,
        )


@pytest.mark.parametrize(
    ("allowed", "expected"),
    [
        (129, 100),
        (50, 50),
        (10, 10),
        (9, 0),
        (0, 0),
        (-5, 0),
    ],
)
def test_request_size_spec_examples(allowed, expected):
    """對應需求：「要確保他不會超出用量」（X API 單次請求上限與最小回傳保護）。
    期望值：allowed < 10 回 0（避免 X 強制回傳 10 則超支）；否則 min(allowed, 100)。
    129→100、50→50、10→10、9→0、0→0、-5→0。
    """
    from core.budget import request_size

    assert request_size(allowed) == expected


def test_cost_of_normal_and_zero():
    """對應需求：「要確保他不會超出用量」（實際讀到的則數記帳）。
    期望值：129 * Decimal("0.005") == Decimal("0.645")；0 * Decimal("0.005") == Decimal("0")。
    """
    from core.budget import cost_of

    assert cost_of(129, Decimal("0.005")) == Decimal("0.645")
    assert cost_of(0, Decimal("0.005")) == Decimal("0")


def test_x_api_source_does_not_call_http_get_when_budget_exhausted():
    """對應需求：「x的話先用api吧 然後要確保他不會超出用量」。
    期望值：month_spent=20（posts_allowed=0）或剩餘僅夠 8 則（request_size=0）時，
    XApiSource.fetch 完全不呼叫 http_get（呼叫次數 0），回傳 []。
    """
    from sources.x_api import XApiSource

    calls = []

    def fake_http_get(url: str, params: dict) -> dict:
        calls.append((url, params))
        return {"meta": {"result_count": 0}}

    since = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)

    exhausted_source = XApiSource(
        http_get=fake_http_get,
        list_id="list-ai-1",
        month_spent=Decimal("20"),
        today_spent=Decimal("0"),
        monthly_budget=Decimal("20"),
        price_per_post=Decimal("0.005"),
        days_in_month=31,
    )
    assert exhausted_source.fetch(since) == []
    assert len(calls) == 0

    below_min_source = XApiSource(
        http_get=fake_http_get,
        list_id="list-ai-1",
        month_spent=Decimal("19.96"),
        today_spent=Decimal("0"),
        monthly_budget=Decimal("20"),
        price_per_post=Decimal("0.005"),
        days_in_month=31,
    )
    assert below_min_source.fetch(since) == []
    assert len(calls) == 0


def test_x_api_source_calls_http_get_once_with_budgeted_max_results():
    """對應需求：「x的話先用api吧 然後要確保他不會超出用量」。
    期望值：規格表第一列（0, 0, 20, 0.005, 31）→ posts_allowed=129 → request_size(129)=100；
    XApiSource.fetch 呼叫 http_get 恰好 1 次，URL 為 https://api.x.com/2/lists/list-ai-1/tweets，
    params["max_results"] == 100，且帶齊 tweet.fields、expansions、user.fields。
    """
    from core.budget import posts_allowed, request_size
    from sources.x_api import XApiSource

    calls = []

    def fake_http_get(url: str, params: dict) -> dict:
        calls.append((url, params))
        return {
            "data": [
                {
                    "id": "9001",
                    "text": "Budgeted AI update",
                    "author_id": "u1",
                    "created_at": "2026-12-08T10:00:00Z",
                    "public_metrics": {
                        "like_count": 3,
                        "retweet_count": 1,
                        "reply_count": 0,
                        "quote_count": 0,
                    },
                }
            ],
            "includes": {"users": [{"id": "u1", "username": "openai"}]},
        }

    expected_max = request_size(
        posts_allowed(
            month_spent=Decimal("0"),
            today_spent=Decimal("0"),
            monthly_budget=Decimal("20"),
            price_per_post=Decimal("0.005"),
            days_in_month=31,
        )
    )
    assert expected_max == 100

    source = XApiSource(
        http_get=fake_http_get,
        list_id="list-ai-1",
        month_spent=Decimal("0"),
        today_spent=Decimal("0"),
        monthly_budget=Decimal("20"),
        price_per_post=Decimal("0.005"),
        days_in_month=31,
    )
    since = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)
    items = source.fetch(since)

    assert len(calls) == 1
    url, params = calls[0]
    assert url == "https://api.x.com/2/lists/list-ai-1/tweets"
    assert params["max_results"] == 100
    assert params["tweet.fields"] == "created_at,public_metrics,author_id"
    assert params["expansions"] == "author_id"
    assert params["user.fields"] == "username"
    assert len(items) == 1
    assert items[0].url == "https://x.com/openai/status/9001"
