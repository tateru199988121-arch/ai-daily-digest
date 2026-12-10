from decimal import Decimal, ROUND_FLOOR


def posts_allowed(
    month_spent: Decimal,
    today_spent: Decimal,
    monthly_budget: Decimal,
    price_per_post: Decimal,
    days_in_month: int,
) -> int:
    if price_per_post <= 0:
        raise ValueError("price_per_post must be positive")
    daily_budget = monthly_budget / days_in_month
    remaining = min(monthly_budget - month_spent, daily_budget - today_spent)
    return max(0, int((remaining / price_per_post).to_integral_value(rounding=ROUND_FLOOR)))


def request_size(allowed: int, api_min: int = 10, api_max: int = 100) -> int:
    if allowed < api_min:
        return 0
    return min(allowed, api_max)


def cost_of(posts: int, price_per_post: Decimal) -> Decimal:
    return posts * price_per_post
