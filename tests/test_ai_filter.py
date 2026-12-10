"""依第 2 輪規格手算的 AI 關鍵字測試。"""

import pytest


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Show HN: An AI agent that writes tests", True),
        ("Rust 1.95 released", False),
        ("MAINTAINERS file explained", False),
        ("OpenAI's new reasoning model", True),
        ("AI-powered search", True),
        ("Fine-tuning Llama 5 on a laptop", True),
        ("生成式 AI 在醫療的應用", True),
        ("台積電法說會重點", False),
        ("", False),
    ],
)
def test_is_ai_related_spec_examples(text, expected):
    """範例 1：逐列照抄規格的九個布林值；AI 子字串 MAIN 不構成整字。"""
    from core.ai_filter import is_ai_related

    assert is_ai_related(text) is expected


def test_all_english_keywords_ignore_case():
    """所有英文關鍵字單獨出現都有左右邊界，轉換大小寫後仍各自為 True。"""
    from core.ai_filter import is_ai_related

    keywords = (
        "AI", "AGI", "LLM", "LLMs", "GPT", "ChatGPT", "OpenAI", "Anthropic",
        "Claude", "Gemini", "DeepMind", "Llama", "Mistral", "Grok", "xAI",
        "Copilot", "RAG", "agent", "agents", "agentic", "transformer",
        "diffusion", "neural", "inference", "embedding", "embeddings",
        "fine-tune", "fine-tuning", "machine learning", "deep learning",
        "Hugging Face", "NVIDIA",
    )
    for keyword in keywords:
        assert is_ai_related(keyword.swapcase()) is True, keyword


@pytest.mark.parametrize(
    "text",
    ["aAI", "AIz", "1AI", "AI2", "xLLMs", "LLMs9", "preOpenAI",
     "OpenAIpost", "agentic7", "fine-tuning9", "machine learning2"],
)
def test_english_keywords_reject_alphanumeric_neighbors(text):
    """英文關鍵字任一側緊接英文字母或數字就沒有整字邊界，故為 False。"""
    from core.ai_filter import is_ai_related

    assert is_ai_related(text) is False


@pytest.mark.parametrize("text", ["(AI)", "_AI_", "AI-powered", "中文AI中文"])
def test_english_keywords_accept_non_alphanumeric_boundaries(text):
    """括號、底線、連字號、中文字皆非英數字；包住 AI 時應為 True。"""
    from core.ai_filter import is_ai_related

    assert is_ai_related(text) is True


@pytest.mark.parametrize(
    "keyword", ["人工智慧", "生成式", "大型語言模型", "語言模型", "機器學習", "深度學習"]
)
def test_chinese_keywords_match_substrings(keyword):
    """中文採子字串比對，各關鍵字置於其他中文字中間仍為 True。"""
    from core.ai_filter import is_ai_related

    assert is_ai_related(f"前文{keyword}後文") is True
