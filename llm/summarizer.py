from typing import Protocol

from core.models import DigestEntry, Item


class Summarizer(Protocol):
    def summarize(self, item: Item) -> DigestEntry: ...

    def extract_keywords(self, item: Item) -> list[str]: ...

    def pick_learning(self, entries: list[DigestEntry]) -> DigestEntry | None: ...


class FakeSummarizer:
    def summarize(self, item: Item) -> DigestEntry:
        return DigestEntry(
            title=item.title,
            summary=item.title,
            url=item.url,
            category="產業",
            score=item.engagement,
        )

    def extract_keywords(self, item: Item) -> list[str]:
        return []

    def pick_learning(self, entries: list[DigestEntry]) -> DigestEntry | None:
        return entries[0] if entries else None
