import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from core.analysis import Analysis, apply_llm_result
from core.models import DigestEntry, Item


class AgySummarizer:
    def __init__(
        self, run: Callable[[str], str] | None = None, model: str = "gemini-4-neon-low"
    ):
        self.model = model
        self.run = run if run is not None else self._run

    def _run(self, prompt: str) -> str:
        try:
            result = subprocess.run(
                [
                    "agy", "-p", prompt, "--sandbox", "--model", self.model,
                    "--output-format", "json", "--print-timeout", "15m",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15 * 60,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"agy 執行失敗：{exc}") from exc
        if result.returncode != 0:
            raise RuntimeError(
                f"agy 結束碼 {result.returncode}：{result.stderr or result.stdout}"
            )
        try:
            payload = json.loads(result.stdout)
        except (ValueError, TypeError) as exc:
            raise RuntimeError("agy 輸出不是合法 JSON") from exc
        if not isinstance(payload, dict) or payload.get("status") != "SUCCESS":
            raise RuntimeError(f"agy 狀態不是 SUCCESS：{payload}")
        response = payload.get("response")
        if not isinstance(response, str):
            raise RuntimeError("agy response 必須是文字")
        return response

    def analyze(self, items: list[Item]) -> tuple[list[Analysis], DigestEntry | None]:
        if not items:
            return [], None
        template = (Path(__file__).resolve().parent.parent / "prompts" / "digest.md").read_text(
            encoding="utf-8"
        )
        data = [
            {
                "id": index,
                "source": item.source,
                "title": item.title,
                "excerpt": item.text_excerpt[:300],
            }
            for index, item in enumerate(items)
        ]
        reply = self.run(template + "\n\n輸入資料：\n" + json.dumps(data, ensure_ascii=False))
        try:
            raw = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
        except (ValueError, TypeError, AttributeError) as exc:
            raise RuntimeError("agy 回覆無法解析為 JSON") from exc
        if not isinstance(raw, dict):
            raise RuntimeError("agy 回覆必須是 JSON 物件")
        return apply_llm_result(items, raw)
