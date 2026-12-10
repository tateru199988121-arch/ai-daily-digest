"""Grok 排程寄信 IMAP 來源：零額外 API 費用讀取 X / Grok 定時整理的小道消息信件。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime
import imaplib
import os
import re

from core.models import Item, ParseResult

URL_PATTERN = re.compile(r"https?://[^\s<>\"'\)\]]+")


def _decode_mime_header(raw: str | None) -> str:
    if not raw:
        return ""
    parts: list[str] = []
    for chunk, encoding in decode_header(raw):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(encoding or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _extract_plain_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if ctype == "text/plain" and "attachment" not in disp:
                payload = part.get_payload(decode=True)
                if payload is not None:
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace")
        return ""
    payload = msg.get_payload(decode=True)
    if payload is None:
        return ""
    charset = msg.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


def parse_grok_email(raw_bytes: bytes) -> ParseResult:
    """解析一封 Grok 排程摘要信件：拆出帶有 X/新聞網址的條目，若無個別網址則整封轉成 1 則快報。"""
    msg = email.message_from_bytes(raw_bytes)
    subject = _decode_mime_header(msg.get("Subject")) or "X / Grok AI 小道消息"
    sender = _decode_mime_header(msg.get("From"))
    raw_date = msg.get("Date")
    if not raw_date:
        return ParseResult([], 1)
    try:
        published_at = parsedate_to_datetime(raw_date)
    except (TypeError, ValueError):
        return ParseResult([], 1)
    if published_at.utcoffset() is None:
        published_at = published_at.replace(tzinfo=timezone.utc)

    body = _extract_plain_body(msg).strip()
    if not body:
        return ParseResult([], 1)

    items: list[Item] = []
    seen_urls: set[str] = set()
    for block in re.split(r"\n\s*\n+", body):
        block_clean = block.strip()
        if not block_clean:
            continue
        urls = URL_PATTERN.findall(block_clean)
        if not urls:
            continue
        url = urls[0].rstrip(".,;:")
        if url in seen_urls:
            continue
        seen_urls.add(url)
        text_no_url = URL_PATTERN.sub("", block_clean).strip(" -•*\n\t")
        first_line = text_no_url.splitlines()[0].strip() if text_no_url else subject
        items.append(
            Item(
                source="x_grok",
                url=url,
                title=first_line[:120] or subject,
                published_at=published_at,
                author=sender or "Grok",
                text_excerpt=text_no_url[:280] or subject,
                engagement=50,
            )
        )

    if not items:
        msg_id = re.sub(r"[^A-Za-z0-9._-]", "", str(msg.get("Message-ID") or "")) or str(
            int(published_at.timestamp())
        )
        items.append(
            Item(
                source="x_grok",
                url=f"https://x.com/i/grok?digest={msg_id}",
                title=subject[:120],
                published_at=published_at,
                author=sender or "Grok",
                text_excerpt=body[:280],
                engagement=50,
            )
        )

    return ParseResult(items, 0)


def _default_imap_fetch(
    host: str, user: str, password: str, sender_filter: str, since: datetime
) -> list[bytes]:
    since_imap = since.astimezone(timezone.utc).strftime("%d-%b-%Y")
    raw_messages: list[bytes] = []
    with imaplib.IMAP4_SSL(host, 993) as client:
        client.login(user, password)
        client.select("INBOX", readonly=True)
        criteria = ["SINCE", since_imap]
        if sender_filter:
            criteria.extend(["FROM", f'"{sender_filter}"'])
        status, data = client.search(None, *criteria)
        if status != "OK" or not data or not data[0]:
            return []
        msg_ids = data[0].split()[-20:]
        for msg_id in msg_ids:
            f_status, msg_data = client.fetch(msg_id, "(RFC822)")
            if f_status == "OK" and msg_data and isinstance(msg_data[0], tuple):
                raw_messages.append(msg_data[0][1])
    return raw_messages


class GrokImapSource:
    name = "x_grok"

    def __init__(
        self,
        *,
        host: str,
        user: str,
        password: str,
        sender_filter: str = "",
        imap_fetch: Callable[[str, str, str, str, datetime], list[bytes]] = _default_imap_fetch,
    ):
        self.host = host.strip()
        self.user = user.strip()
        self.password = password
        self.sender_filter = sender_filter.strip()
        self.imap_fetch = imap_fetch

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        raw_emails = self.imap_fetch(
            self.host, self.user, self.password, self.sender_filter, since
        )
        items: list[Item] = []
        for raw in raw_emails:
            parsed = parse_grok_email(raw)
            items.extend(item for item in parsed.items if item.published_at >= since)
        return items


def build_grok_imap_source_from_env() -> GrokImapSource | None:
    """若環境變數已設定 IMAP_HOST / IMAP_USER / IMAP_PASSWORD 則啟用，否則回傳 None。"""
    host = os.environ.get("IMAP_HOST", "").strip()
    user = os.environ.get("IMAP_USER", "").strip()
    password = os.environ.get("IMAP_PASSWORD", "").strip()
    if not host or not user or not password:
        return None
    sender_filter = os.environ.get("GROK_SENDER_FILTER", "").strip()
    return GrokImapSource(
        host=host,
        user=user,
        password=password,
        sender_filter=sender_filter,
    )
