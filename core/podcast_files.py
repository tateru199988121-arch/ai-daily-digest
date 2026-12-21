"""從本機 MP3 與已上傳集數的 JSON 建立共同清單。"""

import json
from pathlib import Path
from typing import Any


def podcast_files(folder: Path) -> dict[Path, dict[str, Any]]:
    episodes = {}
    for path in folder.glob("*.json"):
        if path.name.startswith("."):
            continue
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        mp3 = path.with_suffix(".mp3")
        if isinstance(meta, dict) and (mp3.is_file() or meta.get("audio_url")):
            episodes[mp3] = meta
    for mp3 in folder.glob("*.mp3"):
        if not mp3.name.startswith("."):
            episodes.setdefault(mp3, {})
    return episodes
