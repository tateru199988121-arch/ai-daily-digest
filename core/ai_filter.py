import re

ENGLISH_KEYWORDS = (
    "AI",
    "AGI",
    "LLM",
    "LLMs",
    "GPT",
    "ChatGPT",
    "OpenAI",
    "Anthropic",
    "Claude",
    "Gemini",
    "DeepMind",
    "Llama",
    "Mistral",
    "Grok",
    "xAI",
    "Copilot",
    "RAG",
    "agent",
    "agents",
    "agentic",
    "transformer",
    "diffusion",
    "neural",
    "inference",
    "embedding",
    "embeddings",
    "fine-tune",
    "fine-tuning",
    "machine learning",
    "deep learning",
    "Hugging Face",
    "NVIDIA",
)

CHINESE_KEYWORDS = (
    "人工智慧",
    "生成式",
    "大型語言模型",
    "語言模型",
    "機器學習",
    "深度學習",
    # 日文 AI 關鍵字
    "人工知能",
    "生成AI",
    "大規模言語モデル",
    "機械学習",
    "ディープラーニング",
    # 韓文 AI 關鍵字
    "인공지능",
    "생성형",
    "거대언어모델",
    "딥러닝",
    "머신러닝",
)

_ENGLISH_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    + "|".join(re.escape(keyword) for keyword in ENGLISH_KEYWORDS)
    + r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def is_ai_related(text: str) -> bool:
    if not text:
        return False
    if any(keyword in text for keyword in CHINESE_KEYWORDS):
        return True
    return bool(_ENGLISH_PATTERN.search(text))
