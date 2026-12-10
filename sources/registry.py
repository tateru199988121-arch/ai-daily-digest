from collections.abc import Callable

from sources.bluesky import BlueskyAiSource
from sources.github_ai import GitHubAiSource
from sources.grok_imap import build_grok_imap_source_from_env
from sources.hf_models import HfModelsSource
from sources.hf_papers import HfPapersSource
from sources.hn import HnSource
from sources.rss import RssSource
from sources.x_live import build_x_source_from_env

RSS_FEEDS: list[tuple[str, str] | tuple[str, str, str]] = [
    ("openai", "https://openai.com/news/rss.xml"),
    ("deepmind", "https://deepmind.google/blog/rss.xml"),
    ("google_ai", "https://blog.google/technology/ai/rss/"),
    ("microsoft_ai", "https://news.microsoft.com/source/topics/ai/feed/"),
    ("nvidia", "https://blogs.nvidia.com/feed/"),
    ("huggingface", "https://huggingface.co/blog/feed.xml"),
    ("mistral", "https://mistral.ai/news/rss"),
    ("techcrunch_ai", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("theverge_ai", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("ithome_ai", "https://www.ithome.com.tw/rss/ai", "Asia/Taipei"),
]

# 擴充 AI 資訊來源（實測 HTTP 200 且穩定更新；格式：(name, url, naive_tz, ai_filter)）
EXTRA_RSS_FEEDS: list[tuple[str, str, str | None, bool]] = [
    ("nvidia_dev", "https://developer.nvidia.com/blog/feed/", None, False),
    ("ms_research", "https://www.microsoft.com/en-us/research/feed/", None, False),
    ("meta_eng_ml", "https://engineering.fb.com/category/ml-applications/feed/", None, False),
    ("aws_ml", "https://aws.amazon.com/blogs/machine-learning/feed/", None, False),
    ("pytorch", "https://pytorch.org/blog/feed/", None, False),
    ("bair", "https://bair.berkeley.edu/blog/feed.xml", None, False),
    ("simon_willison", "https://simonwillison.net/atom/everything/", None, True),
    ("mit_tr_ai", "https://www.technologyreview.com/topic/artificial-intelligence/feed", None, False),
    ("wired_ai", "https://www.wired.com/feed/tag/ai/latest/rss", None, False),
    ("arstechnica_ai", "https://arstechnica.com/ai/feed/", None, False),
    ("technews_ai", "https://technews.tw/category/ai/feed/", None, False),
    ("inside_tw", "https://www.inside.com.tw/feed/rss", None, True),
]


def build_sources(
    http_get_text: Callable[[str], str],
    http_get_json: Callable[[str, dict], dict | list],
) -> list:
    sources: list = []
    for entry in RSS_FEEDS:
        name, url = entry[0], entry[1]
        naive_tz = entry[2] if len(entry) > 2 else None
        sources.append(RssSource(name, url, http_get_text, naive_tz=naive_tz))
    sources.append(HnSource(http_get_json))
    sources.append(HfPapersSource(http_get_json))
    return sources


def build_all_sources(
    http_get_text: Callable[[str], str],
    http_get_json: Callable[[str, dict], dict | list],
) -> list:
    """回傳完整 AI 資訊來源（26 個免費來源；若環境變數有設 X API 或 Grok IMAP 則自動加入）。"""
    sources = build_sources(http_get_text, http_get_json)
    for name, url, naive_tz, ai_filter in EXTRA_RSS_FEEDS:
        sources.append(
            RssSource(name, url, http_get_text, naive_tz=naive_tz, ai_filter=ai_filter)
        )
    sources.append(GitHubAiSource(http_get_json))
    sources.append(HfModelsSource(http_get_json))
    sources.append(BlueskyAiSource(http_get_json))
    x_source = build_x_source_from_env()
    if x_source is not None:
        sources.append(x_source)
    grok_source = build_grok_imap_source_from_env()
    if grok_source is not None:
        sources.append(grok_source)
    return sources
