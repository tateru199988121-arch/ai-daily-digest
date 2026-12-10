"""官方 X API v2 預算持久化來源：串接既有的 XApiSource 與 Decimal 預算護欄。"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from core.budget import cost_of
from core.models import Item
from sources.http import get_json_with_headers
from sources.x_api import XApiSource

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
DEFAULT_LEDGER_PATH = Path("output/x_budget_ledger.json")
DEFAULT_MONTHLY_BUDGET = Decimal("15")
DEFAULT_PRICE_PER_POST = Decimal("0.005")


def _safe_decimal(raw: str | None, fallback: Decimal) -> Decimal:
    if not raw:
        return fallback
    try:
        val = Decimal(raw.strip())
        return val if val > 0 else fallback
    except (InvalidOperation, ValueError):
        return fallback


def load_budget_ledger(path: Path, now: datetime) -> tuple[Decimal, Decimal]:
    """讀取當月與當日已花費（台灣時間切分），跨日／跨月自動歸零。"""
    local_now = now.astimezone(TAIPEI_TZ)
    month_key = local_now.strftime("%Y-%m")
    day_key = local_now.strftime("%Y-%m-%d")
    if not path.is_file():
        return Decimal("0"), Decimal("0")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return Decimal("0"), Decimal("0")
    if not isinstance(data, dict):
        return Decimal("0"), Decimal("0")

    month_spent = (
        _safe_decimal(str(data.get("month_spent", "0")), Decimal("0"))
        if data.get("month") == month_key
        else Decimal("0")
    )
    today_spent = (
        _safe_decimal(str(data.get("today_spent", "0")), Decimal("0"))
        if data.get("day") == day_key
        else Decimal("0")
    )
    return month_spent, today_spent


def save_budget_ledger(
    path: Path, now: datetime, month_spent: Decimal, today_spent: Decimal
) -> None:
    local_now = now.astimezone(TAIPEI_TZ)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "month": local_now.strftime("%Y-%m"),
        "day": local_now.strftime("%Y-%m-%d"),
        "month_spent": str(month_spent),
        "today_spent": str(today_spent),
        "updated_at": local_now.isoformat(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _make_x_http_get(bearer_token: str) -> Callable[[str, dict], dict]:
    def _get(url: str, params: dict) -> dict:
        return get_json_with_headers(
            url,
            params=params,
            headers={"Authorization": f"Bearer {bearer_token}"},
        )

    return _get


class BudgetedXListSource:
    """帶持久化 Decimal 預算帳本的官方 X List 來源，每次讀到幾則即精準記帳。"""

    name = "x"

    def __init__(
        self,
        *,
        bearer_token: str,
        list_id: str,
        monthly_budget: Decimal = DEFAULT_MONTHLY_BUDGET,
        price_per_post: Decimal = DEFAULT_PRICE_PER_POST,
        ledger_path: Path = DEFAULT_LEDGER_PATH,
        http_get: Callable[[str, dict], dict] | None = None,
        now_fn: Callable[[], datetime] = lambda: datetime.now(TAIPEI_TZ),
    ):
        self.bearer_token = bearer_token.strip()
        self.list_id = list_id.strip()
        self.monthly_budget = monthly_budget
        self.price_per_post = price_per_post
        self.ledger_path = Path(ledger_path)
        self.http_get = http_get if http_get is not None else _make_x_http_get(self.bearer_token)
        self.now_fn = now_fn

    def fetch(self, since: datetime) -> list[Item]:
        now = self.now_fn()
        local_now = now.astimezone(TAIPEI_TZ)
        days_in_month = calendar.monthrange(local_now.year, local_now.month)[1]
        month_spent, today_spent = load_budget_ledger(self.ledger_path, now)

        returned_count = 0

        def _counting_get(url: str, params: dict) -> dict:
            nonlocal returned_count
            payload = self.http_get(url, params)
            if isinstance(payload, dict) and isinstance(payload.get("data"), list):
                returned_count += len(payload["data"])
            return payload

        inner = XApiSource(
            http_get=_counting_get,
            list_id=self.list_id,
            month_spent=month_spent,
            today_spent=today_spent,
            monthly_budget=self.monthly_budget,
            price_per_post=self.price_per_post,
            days_in_month=days_in_month,
        )
        items = inner.fetch(since)
        if returned_count > 0:
            spent = cost_of(returned_count, self.price_per_post)
            save_budget_ledger(
                self.ledger_path,
                now,
                month_spent + spent,
                today_spent + spent,
            )
        return items


def build_x_source_from_env(
    *, ledger_path: Path = DEFAULT_LEDGER_PATH
) -> BudgetedXListSource | None:
    """若環境變數已設定 X_BEARER_TOKEN 與 X_LIST_ID 則啟用，否則回傳 None。"""
    token = os.environ.get("X_BEARER_TOKEN", "").strip()
    list_id = os.environ.get("X_LIST_ID", "").strip()
    if not token or not list_id:
        return None
    monthly_budget = _safe_decimal(
        os.environ.get("X_MONTHLY_BUDGET_USD"), DEFAULT_MONTHLY_BUDGET
    )
    price_per_post = _safe_decimal(
        os.environ.get("X_PRICE_PER_POST_USD"), DEFAULT_PRICE_PER_POST
    )
    return BudgetedXListSource(
        bearer_token=token,
        list_id=list_id,
        monthly_budget=monthly_budget,
        price_per_post=price_per_post,
        ledger_path=ledger_path,
    )
