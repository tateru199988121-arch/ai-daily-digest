from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo


def parse_time(s: str) -> datetime:
    try:
        result = datetime.fromisoformat(s)
    except ValueError:
        result = parsedate_to_datetime(s)
    if result.utcoffset() is None:
        raise ValueError("time must include a timezone")
    return result


def digest_window(
    issue_date: date, tz: str = "Asia/Taipei", hour: int = 7
) -> tuple[datetime, datetime]:
    zone = ZoneInfo(tz)
    start = datetime.combine(issue_date - timedelta(days=1), time(hour), zone)
    end = datetime.combine(issue_date, time(hour), zone)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def in_window(dt: datetime, window: tuple[datetime, datetime]) -> bool:
    if dt.utcoffset() is None:
        raise ValueError("dt must include a timezone")
    start, end = window
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("window must include timezones")
    return start <= dt < end
