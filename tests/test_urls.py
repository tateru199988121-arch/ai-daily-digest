"""core/urls.py 的規格測試。"""

import pytest


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        (
            "http://www.openai.com/blog/gpt-6/?utm_source=x&ref=hn",
            "https://openai.com/blog/gpt-6?ref=hn",
        ),
        (
            "https://twitter.com/sama/status/123?s=20&t=abc",
            "https://x.com/sama/status/123",
        ),
        (
            "https://mobile.twitter.com/OpenAI/status/456",
            "https://x.com/OpenAI/status/456",
        ),
        (
            "https://example.com/a?fbclid=zz&b=2&a=1",
            "https://example.com/a?a=1&b=2",
        ),
        (
            "https://example.com/post#comments",
            "https://example.com/post",
        ),
        (
            "https://OpenAI.com/Blog/",
            "https://openai.com/Blog",
        ),
        (
            "https://example.com/",
            "https://example.com",
        ),
    ],
)
def test_canonical_url_spec_examples(raw_url, expected):
    """對應需求：「有關ai的相關一切」（多來源同一件事只出現一次，先做網址正規化）。
    期望值：依介面規格範例，統一 https、去 www./mobile.、twitter.com→x.com、
    去追蹤參數（utm_*、fbclid、x.com 的 s/t）與 fragment、去結尾斜線、網域小寫但保留路徑大小寫、參數排序。
    """
    from core.urls import canonical_url

    assert canonical_url(raw_url) == expected


def test_canonical_url_idempotent_and_x_tracking_params():
    """對應需求：「有關ai的相關一切」（正規化邊界與冪等性）。
    期望值：x.com 網址本身的 s、t 與 utm_* 參數也會被移除；已正規化的網址再次呼叫結果不變。
    """
    from core.urls import canonical_url

    normalized = canonical_url("https://x.com/OpenAI/status/999?s=20&t=xyz&utm_medium=social")
    assert normalized == "https://x.com/OpenAI/status/999"
    assert canonical_url(normalized) == normalized
