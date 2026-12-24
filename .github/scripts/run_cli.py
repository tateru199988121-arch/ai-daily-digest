"""執行 `python -m <模組>`，把程式錯誤和暫時錯誤分開。

Python 對任何未攔截的例外都回傳 1，和 CLI 自己判定的「暫時失敗」分不出來。
這裡把網路類例外維持為 1（可略過），其他例外（ImportError、SyntaxError、程式 bug）
改成 70，讓 workflow 把整次執行標成失敗。
放在 .github/ 底下：回退到舊版程式時不會跟著被換掉。
"""

import os
import runpy
import sys
import traceback

CODE_ERROR = 70


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    httpx = sys.modules.get("httpx")
    return httpx is not None and isinstance(exc, httpx.HTTPError)


def main() -> None:
    module = sys.argv[1]
    sys.argv = [module, *sys.argv[2:]]
    sys.path[0] = os.getcwd()  # 和 python -m 一樣從目前目錄找模組
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    except Exception as exc:
        traceback.print_exc()
        raise SystemExit(1 if _is_transient(exc) else CODE_ERROR)


if __name__ == "__main__":
    main()
