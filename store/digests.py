"""讀取已出刊日報並成對更新 Markdown 與 JSON。"""

import fcntl
import json
import logging
import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

LOGGER = logging.getLogger(__name__)


def _pending(path: Path) -> Path:
    return path.with_name(f".digest-{path.stem}.pending")


def read_digest(path: Path) -> dict[str, Any] | None:
    """忽略非日報檔並隔離壞檔，讓日報排程可在下次重試。"""
    try:
        if date.fromisoformat(path.stem).isoformat() != path.stem:
            return None
    except ValueError:
        return None

    pending = _pending(path)
    try:
        if pending.exists():
            raise ValueError("中斷的日報寫入")
        data = json.loads(path.read_text(encoding="utf-8"))
        if pending.exists():
            raise ValueError("日報正在寫入")
        if not isinstance(data, dict) or data.get("date") != path.stem:
            raise ValueError("日報日期與檔名不符")
        entries = data.get("entries")
        if not isinstance(entries, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("title"), str)
            or not row["title"].strip() for row in entries
        ):
            raise ValueError("日報 entries 必須是含標題的物件陣列")
        return data
    except (OSError, ValueError) as exc:
        LOGGER.warning("略過日報 %s：%s", path.name, exc)
        return None


def write_digest(path: Path, markdown: str, document: dict) -> None:
    """先備妥兩檔，再序列化替換。中斷記號保留至下次成功寫入。"""
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".digest-stage-", dir=directory) as staging:
        staged_json = Path(staging) / f".digest-{path.name}"
        staged_md = staged_json.with_suffix(".md")
        staged_md.write_text(markdown, encoding="utf-8")
        staged_json.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        # 鎖住目錄本身，避免另建長駐鎖檔及寫入程序相互交錯。
        fd = os.open(directory, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            pending = _pending(path)
            pending.touch()
            os.replace(staged_md, path.with_suffix(".md"))
            os.replace(staged_json, path)
            pending.unlink()
        finally:
            os.close(fd)
