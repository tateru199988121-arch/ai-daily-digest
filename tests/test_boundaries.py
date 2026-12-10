"""架構邊界測試：以 ast 掃描各資料夾的 import，擋住越界依賴。"""

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_IMPORTS: dict[str, set[str]] = {
    "core": {
        "llm",
        "sources",
        "store",
        "cli",
        "httpx",
        "requests",
        "feedparser",
        "imaplib",
        "urllib.request",
    },
    "llm": {"sources", "store", "cli"},
    "sources": {"llm", "cli"},
    "store": {"llm", "sources", "cli"},
}


def _extract_imports_from_source(source: str) -> set[str]:
    tree = ast.parse(source)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            for alias in node.names:
                if alias.name != "*":
                    found.add(f"{node.module}.{alias.name}")
    return found


def _matches_forbidden(imported: str, forbidden: set[str]) -> bool:
    for rule in forbidden:
        if imported == rule or imported.startswith(f"{rule}."):
            return True
    return False


def _find_violations(folder: Path, forbidden: set[str]) -> list[str]:
    if not folder.exists():
        return []
    violations: list[str] = []
    for py_file in sorted(folder.rglob("*.py")):
        imports = _extract_imports_from_source(py_file.read_text(encoding="utf-8"))
        for imp in sorted(imports):
            if _matches_forbidden(imp, forbidden):
                rel = py_file.relative_to(PROJECT_ROOT)
                violations.append(f"{rel} imports forbidden module {imp!r}")
    return violations


def test_folder_import_boundaries():
    """對應需求：「架構邊界：core/ 不准 import 網路、LLM、資料庫」（詳見 docs/介面規格.md）。
    期望值：掃描 core/、llm/、sources/、store/ 底下所有 .py 檔，違規清單必須為空；
    資料夾尚不存在時視為沒有違規。
    """
    all_violations: list[str] = []
    for folder_name, forbidden in FORBIDDEN_IMPORTS.items():
        all_violations.extend(_find_violations(PROJECT_ROOT / folder_name, forbidden))

    assert all_violations == [], "\n".join(all_violations)


def test_boundary_checker_detects_forbidden_and_allows_clean_imports():
    """對應需求：「架構邊界」（驗證 AST 檢查邏輯本身的正常與違規案例）。
    期望值：標準庫 import（datetime、decimal）無違規；
    import requests、from llm.summarizer import FakeSummarizer、from urllib import request 皆被判定違規。
    """
    core_rules = FORBIDDEN_IMPORTS["core"]

    clean_imports = _extract_imports_from_source(
        "from datetime import datetime\nfrom decimal import Decimal\nimport urllib.parse\n"
    )
    assert [imp for imp in clean_imports if _matches_forbidden(imp, core_rules)] == []

    bad_imports = _extract_imports_from_source(
        "import requests\nfrom llm.summarizer import FakeSummarizer\nfrom urllib import request\n"
    )
    caught = sorted(imp for imp in bad_imports if _matches_forbidden(imp, core_rules))
    assert "requests" in caught
    assert "llm.summarizer" in caught
    assert "urllib.request" in caught
