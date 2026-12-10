from datetime import date

from core.models import DigestEntry


SOURCE_NAMES: dict[str, str] = {
    "hn": "Hacker News",
    "hf_papers": "HF Papers",
    "x": "X",
}


def _source_name(source: str) -> str:
    if source.startswith("rss:"):
        return source[4:]
    return SOURCE_NAMES.get(source, source)


def _render_entry(entry: DigestEntry) -> str:
    base = f"- [{entry.title}]({entry.url})\n  {entry.summary}"
    if not entry.related:
        return base
    links = "、".join(
        f"[{_source_name(source)}]({url})" for url, source in entry.related
    )
    return f"{base}\n  另見：{links}"


def render_digest(
    issue_date: date,
    entries: list[DigestEntry],
    keywords: list[str],
    learn: DigestEntry | None,
) -> str:
    ranked = sorted(entries, key=lambda entry: entry.score, reverse=True)
    sections = [
        f"# AI 每日日報 {issue_date.isoformat()}",
        "## 🔥 今日三大重點",
    ]
    sections.extend(_render_entry(entry) for entry in ranked[:3])
    sections.append("## 📰 其他消息")
    categories: dict[str, list[DigestEntry]] = {}
    for entry in ranked[3:]:
        categories.setdefault(entry.category, []).append(entry)
    for category, category_entries in categories.items():
        sections.append(f"### {category}")
        sections.extend(_render_entry(entry) for entry in category_entries)
    sections.append("## 📈 今日關鍵字")
    sections.append("、".join(keywords) if keywords else "（今天沒有明顯上升的關鍵字）")
    sections.append("## 🎓 今天可以學什麼")
    sections.append(_render_entry(learn) if learn is not None else "（今天沒有推薦）")
    return "\n\n".join(sections) + "\n"
