from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Item:
    source: str
    url: str
    title: str
    published_at: datetime
    author: str = ""
    text_excerpt: str = ""
    engagement: int = 0

    def __post_init__(self):
        if self.published_at.utcoffset() is None:
            raise ValueError("published_at must include a timezone")
        object.__setattr__(self, "text_excerpt", self.text_excerpt[:280])


@dataclass(frozen=True)
class ParseResult:
    items: list[Item]
    skipped: int


@dataclass(frozen=True)
class DigestEntry:
    title: str
    summary: str
    url: str
    category: str
    score: int
    related: tuple[tuple[str, str], ...] = ()
