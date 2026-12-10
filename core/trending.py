from fractions import Fraction


def count_keywords(per_item: list[list[str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for keywords in per_item:
        for keyword in dict.fromkeys(keywords):
            counts[keyword] = counts.get(keyword, 0) + 1
    return counts


def rising_keywords(
    today: dict[str, int], prev7: dict[str, int], min_count: int = 3, ratio: int = 2
) -> list[str]:
    baselines = {keyword: Fraction(prev7.get(keyword, 0), 7) for keyword in today}
    selected = [
        keyword
        for keyword, count in today.items()
        if count >= min_count and count >= ratio * baselines[keyword]
    ]
    return sorted(selected, key=lambda keyword: (-(today[keyword] - baselines[keyword]), keyword))
