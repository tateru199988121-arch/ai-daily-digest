"""正式步驟開跑前確認：同一個 python 能 import 必要套件和全部程式模組。

缺套件、語法錯誤在這裡直接讓 run 失敗，不會被後面的「略過」吞掉。
放在 .github/ 底下：回退到舊版程式時不會跟著被換掉，模組清單依現有檔案決定。
"""

import importlib
import os
import sys
from pathlib import Path

THIRD_PARTY = ("httpx", "feedparser", "edge_tts")  # edge_tts 是用到才 import
PACKAGES = ("cli", "core", "llm", "site_builder", "sources", "store")


def module_names(root: Path):
    yield from THIRD_PARTY
    for package in PACKAGES:
        for path in sorted((root / package).rglob("*.py")):
            parts = path.relative_to(root).with_suffix("").parts
            if parts[-1] != "__main__":
                yield ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def main() -> int:
    sys.path[0] = os.getcwd()
    failures = []
    for name in module_names(Path.cwd()):
        try:
            importlib.import_module(name)
        except Exception as exc:
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
    if failures:
        print(f"::error::執行環境無法載入程式（{sys.executable}）")
        print("\n".join(failures))
        return 1
    print(f"執行環境檢查通過：{sys.executable}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
